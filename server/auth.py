# server/auth.py
"""
Autentifikačná a autorizačná vrstva.
Zabezpečuje:
- Hashovanie hesiel pomocou knižnice bcrypt.
- Overovanie hesiel a generovanie JWT tokenov.
- Definíciu rolí: 'admin' a 'clen'.
- Fast-path závislosti (Dependencies) pre FastAPI: get_current_user, require_admin a kontrolu prístupu k staniciam (M:N).
"""

import os
from datetime import datetime, timedelta
from typing import Optional, List
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt

from server.db import fetch_one, execute_query
from server.modely import PouzivatelCreate, PouzivatelLogin, Token

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "meteostanica-super-secret-jwt-key-2026")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hodín

ROLE_ADMIN = "admin"
ROLE_CLEN = "clen"
ROLY = [ROLE_ADMIN, ROLE_CLEN]

security = HTTPBearer(auto_error=True)


# --- BCRYPT HASHOVANIE A OVEROVANIE ---

def hash_heslo(heslo: str) -> str:
    """Zahašuje heslo pomocou knižnice bcrypt s bezpečnou soľou."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(heslo.encode("utf-8"), salt).decode("utf-8")


def over_heslo(plain_heslo: str, hashed_heslo: str) -> bool:
    """Overí plain text heslo voči uloženému bcrypt hashu."""
    try:
        return bcrypt.checkpw(plain_heslo.encode("utf-8"), hashed_heslo.encode("utf-8"))
    except Exception:
        return False


# --- JWT TOKEN OPERÁCIE ---

def vytvor_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Vytvorí podpísaný JWT token s expiráciou."""
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# --- BIZNIS LOGIKA PRE REGISTRÁCIU A PRIHLÁSENIE ---

def registruj_pouzivatela(udaje: PouzivatelCreate) -> dict:
    """
    Zaregistruje nového používateľa:
    - Overí unikátnosť mena.
    - Zahašuje heslo cez bcrypt.
    - Uloží do tabuľky pouzivatelia pomocou parametrizovaného dopytu (?).
    """
    existujuci = fetch_one("SELECT id FROM pouzivatelia WHERE meno = ?", (udaje.meno,))
    if existujuci:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Používateľské meno '{udaje.meno}' je už obsadené."
        )

    rola = udaje.rola if udaje.rola in ROLY else ROLE_CLEN
    hashovany = hash_heslo(udaje.heslo)

    execute_query(
        "INSERT INTO pouzivatelia (meno, heslo_hash, rola) VALUES (?, ?, ?)",
        (udaje.meno, hashovany, rola)
    )

    novy = fetch_one("SELECT id, meno, rola, vytvorene FROM pouzivatelia WHERE meno = ?", (udaje.meno,))
    return {
        "id": novy[0],
        "meno": novy[1],
        "rola": novy[2],
        "vytvorene": novy[3]
    }


def prihlas_pouzivatela(udaje: PouzivatelLogin) -> Token:
    """
    Overí prihlasovacie údaje a vráti JWT token.
    """
    pouzivatel = fetch_one(
        "SELECT id, meno, heslo_hash, rola FROM pouzivatelia WHERE meno = ?",
        (udaje.meno,)
    )

    if not pouzivatel or not over_heslo(udaje.heslo, pouzivatel[2]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nesprávne prihlasovacie meno alebo heslo.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id, meno, _, rola = pouzivatel
    token_data = {
        "sub": str(user_id),
        "meno": meno,
        "rola": rola
    }
    token_str = vytvor_access_token(token_data)

    return Token(
        access_token=token_str,
        token_type="bearer",
        id=user_id,
        meno=meno,
        rola=rola
    )


# --- FASTAPI DEPENDENCIES PRE AUTORIZÁCIU A KONTROLU PRÍSTUPU ---

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    """
    Overí bearer token z hlavičky Authorization a načíta aktuálneho používateľa.
    Vracia dict: {"id": int, "meno": str, "rola": str}.
    V prípade neplatného tokenu vracia HTTP 401 Unauthorized.
    """
    token = credentials.credentials
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Neplatný alebo expirovaný autentifikačný token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        sub = payload.get("sub")
        if sub is None:
            raise credentials_exception
        user_id = int(sub)
    except (JWTError, ValueError):
        raise credentials_exception

    row = fetch_one("SELECT id, meno, rola FROM pouzivatelia WHERE id = ?", (user_id,))
    if not row:
        raise credentials_exception

    return {"id": row[0], "meno": row[1], "rola": row[2]}


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """
    Kontrola roly: Povolí operáciu iba používateľom s rolou 'admin'.
    Inak vyvolá HTTP 403 Forbidden.
    """
    if current_user["rola"] != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Na túto operáciu sa vyžaduje rola 'admin' (úpravy a zápis dát)."
        )
    return current_user


def check_station_access(current_user: dict, stanica_id: int) -> bool:
    """
    Kontrola prístupu: Admin vidí všetky stanice.
    Člen vidí iba stanice, ktoré má priradené v M:N tabuľke pouzivatelia_stanice.
    Ak nemá prístup, vyvolá HTTP 403 Forbidden.
    """
    if current_user["rola"] == ROLE_ADMIN:
        return True

    row = fetch_one(
        "SELECT 1 FROM pouzivatelia_stanice WHERE pouzivatel_id = ? AND stanica_id = ?",
        (current_user["id"], stanica_id)
    )
    if not row:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Nemáte oprávnenie na zobrazenie údajov meteostanice s ID {stanica_id}."
        )
    return True

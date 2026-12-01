# server/modely.py
"""
Pydantic modely pre validáciu vstupov a výstupov API.
Definujú štruktúry pre používateľov, stanice, merania, autentifikáciu a CSV import.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


# ==========================================
# POUŽÍVATELIA & AUTENTIFIKÁCIA
# ==========================================

class PouzivatelBase(BaseModel):
    meno: str = Field(..., min_length=3, max_length=50, description="Používateľské meno")
    rola: str = Field("clen", pattern="^(admin|clen)$", description="Rola v systéme: 'admin' alebo 'clen'")


class PouzivatelCreate(PouzivatelBase):
    heslo: str = Field(..., min_length=6, max_length=128, description="Heslo (min. 6 znakov)")


class PouzivatelLogin(BaseModel):
    meno: str = Field(..., description="Používateľské meno")
    heslo: str = Field(..., description="Heslo")


class PouzivatelResponse(PouzivatelBase):
    id: int
    vytvorene: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    id: int
    meno: str
    rola: str


class TokenData(BaseModel):
    sub: Optional[str] = None
    rola: Optional[str] = None


# ==========================================
# METEOSTANICE
# ==========================================

class StanicaBase(BaseModel):
    nazov: str = Field(..., min_length=2, max_length=100, description="Názov stanice")
    lokalita: str = Field(..., min_length=2, max_length=100, description="Geografická lokalita")
    nadmorska_vyska: Optional[float] = Field(0.0, ge=-500.0, le=9000.0, description="Nadmorská výška v metroch")


class StanicaCreate(StanicaBase):
    pass


class StanicaUpdate(BaseModel):
    nazov: Optional[str] = Field(None, min_length=2, max_length=100)
    lokalita: Optional[str] = Field(None, min_length=2, max_length=100)
    nadmorska_vyska: Optional[float] = Field(None, ge=-500.0, le=9000.0)


class StanicaResponse(StanicaBase):
    id: int
    vytvorene: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# MERANIA
# ==========================================

class MeranieBase(BaseModel):
    stanica_id: int = Field(..., description="ID priradenej stanice")
    teplota: float = Field(..., ge=-60.0, le=65.0, description="Nameraná teplota v °C")
    vlhkost: float = Field(..., ge=0.0, le=100.0, description="Relatívna vlhkosť v %")
    zrazky: float = Field(0.0, ge=0.0, le=500.0, description="Úhrn zrážok v mm")
    cas: Optional[datetime] = Field(None, description="Čas merania (predvolene aktuálny čas)")


class MeranieCreate(MeranieBase):
    pass


class MeranieUpdate(BaseModel):
    stanica_id: Optional[int] = None
    teplota: Optional[float] = Field(None, ge=-60.0, le=65.0)
    vlhkost: Optional[float] = Field(None, ge=0.0, le=100.0)
    zrazky: Optional[float] = Field(None, ge=0.0, le=500.0)
    cas: Optional[datetime] = None


class MeranieResponse(BaseModel):
    id: int
    stanica_id: int
    stanica_nazov: Optional[str] = None
    teplota: float
    vlhkost: float
    zrazky: float
    cas: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# M:N PRIRADENIE & CSV IMPORT
# ==========================================

class PouzivatelStanicaAssign(BaseModel):
    stanica_id: int


class CSVImportErrorDetail(BaseModel):
    riadok: int
    chyba: str
    hodnoty: Dict[str, Any]


class CSVImportResult(BaseModel):
    uspesne: int
    chybne: int
    chyby: List[CSVImportErrorDetail]

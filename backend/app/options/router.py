from fastapi import APIRouter, HTTPException, Query

from backend.app.options import scenarios as scn, volhist as vh
from backend.app.options import service as sv
from backend.app.options import chain as ch
from backend.app.options import tickers as tk
from backend.app.options.schemas import (
    GreeksRequest,
    GreeksResult,
    MetaResult,
    RunRequest,
    ReplayResult,
    VarResult,
    ScenarioRequest,
    ScenarioResult,
    SweepRequest,
    SweepResult,
    PolygonFetchRequest,
    PolygonFetchResult,
    VolRequest,
    VolHistory,
    TreeRequest,
    TreeResult,
    ChainRequest,
    ChainResult,
    TickerSearchResult,
)

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/meta", response_model=MetaResult)
def meta(source: str = "class", ticker: str = "USATECH") -> MetaResult:
    try:
        return sv.meta(source, ticker)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.get("/tickers", response_model=TickerSearchResult)
def tickers(q: str = Query("", max_length=40), limit: int = Query(20, ge=1, le=50)) -> TickerSearchResult:
    return tk.search(q, limit)


@router.post("/greeks", response_model=GreeksResult)
def greeks(req: GreeksRequest) -> GreeksResult:
    try:
        return sv.greeks(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/replay", response_model=ReplayResult)
def replay(req: RunRequest) -> ReplayResult:
    try:
        return sv.replay(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/var", response_model=VarResult)
def var(req: RunRequest) -> VarResult:
    try:
        return sv.var(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/scenarios", response_model=ScenarioResult)
def scenarios(req: ScenarioRequest) -> ScenarioResult:
    try:
        return scn.scenario_grid(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/sweep", response_model=SweepResult)
def sweep(req: SweepRequest) -> SweepResult:
    try:
        return sv.sweep(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/polygon/fetch", response_model=PolygonFetchResult)
def polygon_fetch(req: PolygonFetchRequest) -> PolygonFetchResult:
    try:
        return sv.polygon_fetch(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/vol", response_model=VolHistory)
def vol_history(req: VolRequest) -> VolHistory:
    try:
        return vh.vol_history(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/tree", response_model=TreeResult)
def tree(req: TreeRequest) -> TreeResult:
    try:
        return sv.tree(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))


@router.post("/chain", response_model=ChainResult)
def chain(req: ChainRequest) -> ChainResult:
    try:
        return ch.chain(req)
    except (sv.DomainError, NotImplementedError) as e:
        raise HTTPException(400, detail=str(e))

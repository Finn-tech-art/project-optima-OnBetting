from __future__ import annotations
from langgraph.graph import StateGraph, END
from pipeline.state import PipelineState
from pipeline.nodes.oracle import oracle
from pipeline.nodes.sifter import sifter
from pipeline.nodes.cross_examiner import cross_examiner
from pipeline.nodes.data_enricher import data_enricher
from pipeline.nodes.syllogizer import syllogizer
from pipeline.nodes.historian import historian
from pipeline.nodes.calibrator import calibrator
from pipeline.nodes.risk_engine import risk_engine
from pipeline.nodes.market_intelligence import market_intelligence
from pipeline.nodes.ranker import ranker


def _has_matches(key: str):
    """Conditional edge: continue if the given state list is non-empty."""
    def check(state: PipelineState) -> str:
        return "continue" if state.get(key) else "end"
    return check


def build_graph() -> StateGraph:
    g = StateGraph(PipelineState)

    # Register all nodes
    g.add_node("oracle",              oracle)
    g.add_node("sifter",             sifter)
    g.add_node("cross_examiner",     cross_examiner)
    g.add_node("data_enricher",      data_enricher)
    g.add_node("syllogizer",         syllogizer)
    g.add_node("historian",          historian)
    g.add_node("calibrator",         calibrator)
    g.add_node("risk_engine",        risk_engine)
    g.add_node("market_intelligence",market_intelligence)
    g.add_node("ranker",             ranker)

    # Entry point
    g.set_entry_point("oracle")

    # Conditional edges — stop early if a gate kills everything
    g.add_conditional_edges("oracle",              _has_matches("oracle_passed"),
                             {"continue": "sifter", "end": END})
    g.add_conditional_edges("sifter",             _has_matches("sifter_passed"),
                             {"continue": "cross_examiner", "end": END})
    g.add_conditional_edges("cross_examiner",     _has_matches("cross_passed"),
                             {"continue": "data_enricher", "end": END})
    g.add_conditional_edges("data_enricher",      _has_matches("enriched"),
                             {"continue": "syllogizer", "end": END})
    g.add_conditional_edges("syllogizer",         _has_matches("syllogized"),
                             {"continue": "historian", "end": END})
    g.add_conditional_edges("historian",          _has_matches("historian_passed"),
                             {"continue": "calibrator", "end": END})
    g.add_conditional_edges("calibrator",         _has_matches("calibrated"),
                             {"continue": "risk_engine", "end": END})
    g.add_conditional_edges("risk_engine",        _has_matches("risk_passed"),
                             {"continue": "market_intelligence", "end": END})
    g.add_conditional_edges("market_intelligence",_has_matches("intelligence_passed"),
                             {"continue": "ranker", "end": END})
    g.add_edge("ranker", END)

    return g.compile()


# Pre-compiled graph — import this for use in workers
pipeline = build_graph()

"""Small LangGraph entry point for preparation; approval/submission are API-gated."""

from langgraph.graph import END, START, StateGraph

from app.graph.application_state import ApplicationPreparationState


def build_application_preparation_graph(service):
    def prepare_node(state):
        try:
            record = service.prepare(
                state["application_id"],
                state.get("application_questions", []),
            )
            return {"preparation": record, "status": "prepared"}
        except KeyError:
            return {"status": "failed", "error_category": "record_not_found"}
        except Exception as error:
            return {"status": "failed", "error_category": type(error).__name__}

    graph = StateGraph(ApplicationPreparationState)
    graph.add_node("prepare_application", prepare_node)
    graph.add_edge(START, "prepare_application")
    graph.add_edge("prepare_application", END)
    return graph.compile()


def run_application_preparation(application_id, *, service, application_questions=None):
    return build_application_preparation_graph(service).invoke({
        "application_id": application_id,
        "application_questions": application_questions or [],
    })


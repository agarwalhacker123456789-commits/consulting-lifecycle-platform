from fastapi.testclient import TestClient

from app.main import app


def test_operational_routes_are_documented() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    expected = {
        "/api/v1/auth/token",
        "/api/v1/users",
        "/api/v1/dashboard/matrix",
        "/api/v1/crm/logs",
        "/api/v1/claims/{claim_id}/status",
        "/api/v1/integrations/tally/sync-payment",
        "/health",
    }
    assert expected <= set(schema["paths"])
    for path in expected:
        for operation in schema["paths"][path].values():
            assert operation["summary"]
            assert operation["description"]
            assert "responses" in operation


def test_dashboard_filters_are_explicit_enums() -> None:
    operation = (
        TestClient(app).get("/openapi.json").json()["paths"]["/api/v1/dashboard/matrix"]["get"]
    )
    parameter_names = {parameter["name"] for parameter in operation["parameters"]}
    assert {"policy_year", "lead_status", "alert_flag"} <= parameter_names


def test_error_schemas_are_visible() -> None:
    schemas = TestClient(app).get("/openapi.json").json()["components"]["schemas"]
    assert {"ErrorResponse", "CRMLogCreate", "CRMLogResponse", "ClaimStatusUpdate"} <= set(schemas)

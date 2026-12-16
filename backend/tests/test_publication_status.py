"""Post-publication status monitor: retractions, corrections, concerns."""
from __future__ import annotations

from datetime import UTC, datetime

import httpx

from app.models import ExternalCache, Paper, PaperPublicationStatus
from app.services.external.crossref_client import CrossrefClient
from app.services.external.openalex_client import OpenAlexClient
from app.services.publication_status_service import (
    check_publication_status,
    derive_status,
    list_alerts,
    parse_crossref_work,
)
from app.services.relevance_classifier import classify_all
from app.services.review_queue import list_queue, refresh_queue
from tests.admin_client import AdminTestClient as TestClient

RETRACTED_DOI = "10.1000/retracted"
CORRECTED_DOI = "10.1000/corrected"


def _crossref_message(doi: str) -> dict:
    if doi == RETRACTED_DOI:
        return {
            "DOI": doi,
            "updated-by": [
                {
                    "DOI": "10.1000/notice-1",
                    "type": "retraction",
                    "source": "retraction-watch",
                    "label": "Retraction",
                    "updated": {"date-parts": [[2026, 3, 4]]},
                }
            ],
        }
    if doi == CORRECTED_DOI:
        return {
            "DOI": doi,
            "updated-by": [{"DOI": "10.1000/err", "type": "erratum", "source": "publisher"}],
        }
    return {"DOI": doi}


def _crossref(fail: bool = False) -> CrossrefClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(404, json={})
        doi = request.url.path.split("/works/")[-1].lower()
        return httpx.Response(200, json={"message": _crossref_message(doi)})

    return CrossrefClient(transport=httpx.MockTransport(handler), max_retries=1)


def _openalex(retracted: set[str], fail: bool = False) -> OpenAlexClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(404, json={})
        dois = request.url.params["filter"].removeprefix("doi:").split("|")
        return httpx.Response(
            200,
            json={
                "results": [
                    {"doi": f"https://doi.org/{d}", "is_retracted": d in retracted}
                    for d in dois
                ]
            },
        )

    return OpenAlexClient(transport=httpx.MockTransport(handler), max_retries=1)


def _set_dois(session) -> None:
    session.get(Paper, "P001").doi = RETRACTED_DOI
    session.get(Paper, "P002").doi = CORRECTED_DOI
    session.commit()


def test_parse_crossref_notices_and_severity():
    notices, is_notice = parse_crossref_work(_crossref_message(RETRACTED_DOI))
    assert not is_notice
    assert notices[0]["status"] == "retracted"
    assert notices[0]["date"] == "2026-03-04"
    assert notices[0]["source"] == "crossref:retraction-watch"
    _, is_notice = parse_crossref_work(
        {"update-to": [{"DOI": "10.1/x", "type": "correction"}]}
    )
    assert is_notice
    assert derive_status([], is_notice=False) == "ok"
    assert (
        derive_status(
            [{"status": "corrected"}, {"status": "retracted"}], is_notice=False
        )
        == "retracted"
    )


def test_check_records_status_and_raises_alert_without_touching_labels(
    seeded_session,
):
    classify_all(seeded_session)
    _set_dois(seeded_session)
    label_before = seeded_session.get(Paper, "P001").classification.label

    summary = check_publication_status(
        seeded_session, crossref=_crossref(), openalex=_openalex(set())
    )
    assert summary.new_alerts == ["P001"]
    assert seeded_session.get(PaperPublicationStatus, "P001").status == "retracted"
    assert seeded_session.get(PaperPublicationStatus, "P002").status == "corrected"
    assert seeded_session.get(Paper, "P001").classification.label == label_before

    alerts = list_alerts(seeded_session)
    assert [a["paper_id"] for a in alerts] == ["P001"]  # corrections don't alert

    # A repeat check is idempotent: no new alert, notices not duplicated.
    again = check_publication_status(
        seeded_session, crossref=_crossref(), openalex=_openalex(set())
    )
    assert again.new_alerts == []
    assert len(seeded_session.get(PaperPublicationStatus, "P001").notices) == 1


def test_openalex_alone_can_flag_retraction(seeded_session):
    classify_all(seeded_session)
    _set_dois(seeded_session)
    check_publication_status(
        seeded_session, crossref=_crossref(fail=True), openalex=_openalex({CORRECTED_DOI})
    )
    row = seeded_session.get(PaperPublicationStatus, "P002")
    assert row.status == "retracted"
    assert row.sources_checked == ["openalex"]


def test_failed_lookup_never_downgrades_a_recorded_retraction(seeded_session):
    classify_all(seeded_session)
    _set_dois(seeded_session)
    check_publication_status(
        seeded_session, crossref=_crossref(), openalex=_openalex(set())
    )
    # Simulate an outage after the cached responses expire.
    seeded_session.query(ExternalCache).delete()
    seeded_session.commit()
    later = datetime(2030, 1, 1, tzinfo=UTC)
    summary = check_publication_status(
        seeded_session,
        crossref=_crossref(fail=True),
        openalex=_openalex(set(), fail=True),
        paper_ids=["P001"],
        now=later,
    )
    assert summary.lookup_failures == 1
    row = seeded_session.get(PaperPublicationStatus, "P001")
    assert row.status == "retracted"
    assert row.notices


def test_alert_raises_review_priority_and_api_acknowledges(seeded_session):
    classify_all(seeded_session)
    _set_dois(seeded_session)
    cls = seeded_session.get(Paper, "P001").classification
    cls.label, cls.confidence = "CORE_RELEVANT", 0.9
    seeded_session.commit()
    check_publication_status(
        seeded_session, crossref=_crossref(), openalex=_openalex(set())
    )
    refresh_queue(seeded_session)
    item = next(i for i in list_queue(seeded_session, limit=500) if i.paper_id == "P001")
    assert any("retracted" in r for r in item.reasons)
    priority_with_alert = item.priority

    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    r = client.get("/publication-status/alerts")
    assert r.status_code == 200
    assert r.json()[0]["paper_id"] == "P001"
    assert r.json()[0]["label"] == "CORE_RELEVANT"
    r = client.post("/publication-status/P001/acknowledge", json={"reviewer": "ssf"})
    assert r.status_code == 200
    assert r.json()["acknowledged_by"] == "ssf"
    assert client.get("/publication-status/alerts").json() == []
    assert client.get("/publication-status/NOPE").status_code == 404

    seeded_session.expire_all()
    refresh_queue(seeded_session)
    assert seeded_session.get(Paper, "P001").classification.review_priority < priority_with_alert


def test_pipeline_step_is_opt_in_and_non_fatal(seeded_session, monkeypatch):
    from app.services import publication_status_service
    from app.services.scheduled_pipeline import run_daily_pipeline

    off = run_daily_pipeline(seeded_session, do_zotero_sync=False)
    assert "publication_status" not in [s["name"] for s in off.steps]

    def boom(*args, **kwargs):
        raise RuntimeError("crossref down")

    monkeypatch.setattr(publication_status_service, "check_publication_status", boom)
    on = run_daily_pipeline(seeded_session, do_zotero_sync=False, do_status_check=True)
    step = next(s for s in on.steps if s["name"] == "publication_status")
    assert on.status == "success"
    assert step["status"] == "skipped"
    assert "crossref down" in step["error"]

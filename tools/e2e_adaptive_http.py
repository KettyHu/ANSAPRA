"""End-to-end HTTP check for API v2 against a locally running ANSAPRA.

Usage:  python tools/e2e_adaptive_http.py [base_url]
Requires the app to be running (guest access is enough).
"""

import json
import sys

import requests

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5055").rstrip("/")

PAPER = (
    "Pectin esterification controls cell wall extensibility in Penium margaritaceum\n\n"
    "The plant cell wall is a dynamic structure that controls growth and defence. "
    "Previous studies have focused on cellulose, although the role of pectin remains unclear.\n\n"
    "We used confocal microscopy and immunolabelling to map homogalacturonan in the wall. "
    "Samples were prepared from 7-day-old cultures and stained with JIM5 antibody.\n\n"
    "Homogalacturonan is defined as a linear polymer of galacturonic acid. "
    "Labelling increased by 38% in the elongation zone (n = 12, p < 0.01). "
    "These results indicate that pectin esterification regulates wall extensibility.\n\n"
    "\u7ec6\u80de\u58c1\u7684\u4e3b\u8981\u6210\u5206\u662f\u7ea4\u7ef4\u7d20\uff0c\u4f46\u679c\u80f6\u5728\u5ef6\u4f38\u751f\u957f\u4e2d\u7684\u4f5c\u7528\u5c1a\u4e0d\u660e\u786e\u3002"
    "\u6211\u4eec\u91c7\u7528\u5171\u805a\u7126\u663e\u5fae\u955c\u5bf9\u679c\u80f6\u8fdb\u884c\u4e86\u514d\u75ab\u6807\u8bb0\u3002"
    "\u7ed3\u679c\u8868\u660e\uff0c\u5728\u4f38\u957f\u533a\u6807\u8bb0\u4fe1\u53f7\u663e\u8457\u589e\u52a0\uff08p < 0.01\uff09\u3002"
)


def main():
    session = requests.Session()

    health = session.get(BASE + "/api/v2/health", timeout=10).json()
    print("[ok] health:", health)

    guest = session.post(BASE + "/api/guest", json={}, timeout=10)
    assert guest.ok, guest.text
    print("[ok] guest login:", guest.json().get("success"))

    prep = session.post(BASE + "/api/v2/paper/prepare",
                        json={"text": PAPER, "title": "cell wall", "language": "zh"}, timeout=20)
    assert prep.ok, prep.text
    plan = prep.json()
    assert plan["units"], "no units"
    print("[ok] prepare: %d units, policy=%s, ability=%.2f" % (
        plan["stats"]["units"], plan["state"]["policy"], plan["stats"]["ability"]))
    print("     banner:", " | ".join(b["code"] for b in plan["banner"]))
    for unit in plan["units"][:6]:
        print("     %s %-8s b=%5.2f p=%4.2f %-5s nav=%s" % (
            unit["unit_id"], unit["type"], unit["b"], unit["p"][unit["mode"]],
            unit["mode"], unit["nav"]))

    first = plan["units"][0]
    unit_detail = session.get(BASE + "/api/v2/unit/%s/%s" % (plan["paper_id"], first["unit_id"]), timeout=10)
    assert unit_detail.ok, unit_detail.text
    assert unit_detail.json()["unit"]["text"] == first["text"], "unit text drift"
    print("[ok] unit detail matches the plan preview")

    refetch = session.get(BASE + "/api/v2/paper/%s" % plan["paper_id"], timeout=10)
    assert refetch.ok, refetch.text
    refetched = refetch.json()
    ref_ids = [u["unit_id"] for u in refetched["units"]]
    prep_ids = [u["unit_id"] for u in plan["units"]]
    assert ref_ids == prep_ids, "replan must keep the cached paper's units"
    print("[ok] replan: cached paper keeps %d stored units/ids" % len(ref_ids))

    item = session.post(BASE + "/api/v2/quiz",
                        json={"paper_id": plan["paper_id"], "unit_id": first["unit_id"], "language": "zh"},
                        timeout=10).json()
    assert item["kind"] in ("CLOZE", "ROLE") and len(item["options"]) == 4
    print("[ok] quiz:", item["kind"], "|", item["question"])
    print("     options:", item["options"])

    graded = session.post(BASE + "/api/v2/answer",
                          json={"paper_id": plan["paper_id"], "unit_id": first["unit_id"],
                                "choice_index": 0, "mode": first["mode"], "expanded": True,
                                "dwell_ms": 21000, "language": "zh"}, timeout=10)
    assert graded.ok, graded.text
    result = graded.json()
    print("[ok] answer: correct=%s b=%.2f (delta %+0.2f) ability=%.2f reward=%.2f" % (
        result["correct"], result["b"], result["b_delta"], result["ability"], result["reward"]))

    fb = session.post(BASE + "/api/v2/feedback",
                      json={"paper_id": plan["paper_id"], "unit_id": plan["units"][1]["unit_id"],
                            "mode": plan["units"][1]["mode"], "expanded": True,
                            "dwell_ms": 15000, "marked": True, "language": "zh"}, timeout=10)
    assert fb.ok, fb.text
    print("[ok] feedback:", json.dumps({k: fb.json()[k] for k in ("b", "ability", "reward")}, ensure_ascii=False))

    prof = session.get(BASE + "/api/v2/profile", timeout=10).json()
    assert prof["events"] >= 2
    print("[ok] profile: events=%d quiz=%s policy=%s" % (
        prof["events"], prof["quiz"], prof["policy"]))
    print("\nHTTP layer OK")


if __name__ == "__main__":
    main()
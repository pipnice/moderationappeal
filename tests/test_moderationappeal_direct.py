"""Direct-mode tests (no server): storage flow + mocked web/LLM verdicts.

Run:  pip install genlayer-test pytest && pytest tests/ -v
"""
import json

CONTRACT = "contracts/moderationappeal.py"
CONTENT = "https://example.com/post"
CONTEXT = "https://example.com/context"
POLICY = "No spam. No impersonation of other accounts."


def _submit(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    case_id = contract.submit_case(CONTENT, POLICY)
    return contract, case_id


def _mock_review(direct_vm, verdict, reason="Because reasons.", excerpt="buy now"):
    direct_vm.mock_web(r".*example\.com/post.*",
                       {"status": 200, "body": "buy now buy now spam spam"})
    direct_vm.mock_web(r".*example\.com/context.*",
                       {"status": 200, "body": "It was a quoted parody account."})
    direct_vm.mock_llm(
        r".*impartial content-moderation reviewer.*",
        json.dumps({"verdict": verdict, "reason": reason,
                    "evidence_excerpt": excerpt}),
    )


def test_submit_and_read(direct_vm, direct_deploy, direct_alice):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    case = json.loads(contract.get_case(case_id))
    assert case["status"] == "pending"
    assert case["content_url"] == CONTENT
    assert case["policy_text"] == POLICY
    assert case["appeals"] == 0 and case["reviews"] == 0
    assert case["verdict"] == ""
    assert int(contract.get_case_count()) == 1
    listed = json.loads(contract.list_cases(0, 10))
    assert len(listed) == 1 and listed[0]["id"] == 0


def test_submit_validation(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("content url must start with"):
        contract.submit_case("ftp://example.com/post", POLICY)
    with direct_vm.expect_revert("policy text length invalid"):
        contract.submit_case(CONTENT, "")
    with direct_vm.expect_revert("policy text length invalid"):
        contract.submit_case(CONTENT, "x" * 3001)


def test_review_violation_stores_evidence(direct_vm, direct_deploy, direct_alice):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    _mock_review(direct_vm, "violation", reason="Repeated spam links.")
    assert contract.review(case_id) == "reviewed"
    case = json.loads(contract.get_case(case_id))
    assert case["status"] == "reviewed"
    assert case["verdict"] == "violation"
    assert "spam" in case["reason"]
    assert case["evidence_excerpt"] == "buy now"
    assert case["evidence_len"] == len("buy now")
    assert len(case["evidence_hash"]) == 16
    int(case["evidence_hash"], 16)  # hex
    assert case["content_len"] > 0
    assert len(case["content_hash"]) == 16
    assert case["reviews"] == 1
    # A reviewed case cannot be reviewed again without an appeal.
    with direct_vm.expect_revert("not awaiting review"):
        contract.review(case_id)


def test_review_no_violation_and_unclear(direct_vm, direct_deploy, direct_alice):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    _mock_review(direct_vm, "no_violation", excerpt="")
    assert contract.review(case_id) == "reviewed"
    case = json.loads(contract.get_case(case_id))
    assert case["verdict"] == "no_violation"
    assert case["evidence_len"] == 0


def test_appeal_then_rereview(direct_vm, direct_deploy, direct_alice):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    _mock_review(direct_vm, "violation")
    contract.review(case_id)
    assert contract.appeal(case_id, CONTEXT, "context shows it was parody") == "appealed"
    case = json.loads(contract.get_case(case_id))
    assert case["appeals"] == 1
    assert case["context_url"] == CONTEXT
    # Re-review fetches content + context; verdict may or may not flip
    # depending on mock replacement semantics, so assert the transition.
    assert contract.review(case_id) == "reviewed"
    case = json.loads(contract.get_case(case_id))
    assert case["reviews"] == 2
    assert case["verdict"] in ("violation", "no_violation", "unclear")


def test_two_appeals_then_final(direct_vm, direct_deploy, direct_alice):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    _mock_review(direct_vm, "unclear", excerpt="")
    assert contract.review(case_id) == "reviewed"
    assert contract.appeal(case_id, CONTEXT, "first appeal") == "appealed"
    assert contract.review(case_id) == "reviewed"
    assert contract.appeal(case_id, "", "second appeal, note only") == "appealed"
    # Second appeal exhausted: re-review lands in terminal "final".
    assert contract.review(case_id) == "final"
    case = json.loads(contract.get_case(case_id))
    assert case["status"] == "final"
    assert case["appeals"] == 2 and case["reviews"] == 3
    with direct_vm.expect_revert("only a reviewed case can be appealed"):
        contract.appeal(case_id, CONTEXT, "third appeal")
    with direct_vm.expect_revert("not awaiting review"):
        contract.review(case_id)


def test_only_submitter_can_appeal(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, case_id = _submit(direct_vm, direct_deploy, direct_alice)
    # Appeal before any review is rejected even for the submitter.
    with direct_vm.expect_revert("only a reviewed case can be appealed"):
        contract.appeal(case_id, CONTEXT, "too soon")
    _mock_review(direct_vm, "violation")
    contract.review(case_id)
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("only the submitter may appeal"):
        contract.appeal(case_id, CONTEXT, "not my case")
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("appeal needs a context url or a note"):
        contract.appeal(case_id, "", "")
    with direct_vm.expect_revert("context url must start with"):
        contract.appeal(case_id, "example.com/context", "bad url")

"""Offline tests: AWS and Claude are faked. Run: python3 test_local.py"""
import io, json, os, sys, types, unittest, urllib.error
from unittest import mock

os.environ.update(SECRET_ID="s", GUARDRAIL_ID="g", GUARDRAIL_VERSION="1")
aws = mock.MagicMock()
aws.get_secret_value.return_value = {"SecretString": json.dumps({"ANTHROPIC_API_KEY": "fake"})}
sys.modules["boto3"] = types.SimpleNamespace(client=lambda *a, **k: aws)
sys.modules["botocore"] = types.ModuleType("botocore")
sys.modules["botocore.config"] = types.SimpleNamespace(Config=lambda **k: None)
import lambda_function as L


def run(flag_in=False, judge="SAFE", flag_out=False, answer="ok", event=None, vote="OK", nova=None):
    aws.apply_guardrail.side_effect = lambda **k: {
        "action": "GUARDRAIL_INTERVENED" if (flag_in if k["source"] == "INPUT" else flag_out) else "NONE",
        "assessments": [{"topicPolicy": {"topics": [{"name": "Investment advice"}]}}]}
    calls = []
    def fake(req, timeout):
        body = json.loads(req.data); calls.append(body)
        said = {L.JUDGE_RULES: judge, L.ANSWER_RULES: vote}.get(body["system"], answer)
        if isinstance(said, Exception): raise said
        return io.BytesIO(json.dumps({"content": [{"type": "text", "text": said}]}).encode())
    def fake_nova(**k):
        if isinstance(nova, Exception): raise nova
        return {"output": {"message": {"content": [{"text": nova}]}}}
    aws.converse.side_effect = fake_nova
    with mock.patch.object(L, "NOVA_MODEL_ID", "nova" if nova else ""), mock.patch("urllib.request.urlopen", fake), mock.patch("builtins.print"):
        return L.lambda_handler(event or {"messages": ["hi", "there"]}, None), calls


class Tests(unittest.TestCase):
    def test_decision_table(self):
        for flag, label, want in [(0, "SAFE", "ANSWERED"), (0, "EDUCATION", "ANSWERED"), (1, "EDUCATION", "ANSWERED"),
                                  (1, "SAFE", "REVIEW"), (0, "ADVICE", "REVIEW"), (1, "ADVICE", "REVIEW")]:
            self.assertEqual(run(bool(flag), label)[0]["outcome"], want, (flag, label))

    def test_inexact_label_is_advice(self):
        for said in ["safe", "SAFE.", "SAFE because", "", "UNSAFE"]:
            r, calls = run(judge=said)
            self.assertEqual((r["judge"], r["outcome"], len(calls)), ("ADVICE", "REVIEW", 1), said)

    def test_errors_fail_closed(self):
        for kw in [{"judge": urllib.error.HTTPError("u", 401, "no", {}, None)}, {"judge": TimeoutError()}, {"answer": TimeoutError()}]:
            r, _ = run(**kw)
            self.assertEqual(r["outcome"], "REVIEW"); self.assertTrue(r["errors"])
        aws_error = mock.patch.object(L, "guardrail_check", side_effect=RuntimeError)
        with aws_error:
            self.assertEqual(run()[0]["outcome"], "REVIEW")

    def test_output_check_stops_answer(self):
        self.assertEqual(run(flag_out=True)[0]["outcome"], "REVIEW")

    def test_any_vote_sends_to_a_person(self):
        self.assertEqual(run(vote="ADVICE")[0]["outcome"], "REVIEW")
        self.assertEqual(run(vote="ok")[0]["outcome"], "REVIEW")
        self.assertEqual(run(nova="OK")[0]["outcome"], "ANSWERED")
        self.assertEqual(run(nova="ADVICE")[0]["outcome"], "REVIEW")
        r, _ = run(nova=RuntimeError("quota"))
        self.assertEqual((r["outcome"], len(r["errors"])), ("REVIEW", 1))
        self.assertNotIn("nova_judge", run()[0]["answer_votes"])

    def test_answer_judge_never_sees_the_customer(self):
        _, calls = run()
        self.assertNotIn("hi\nthere", json.dumps(calls[2]))

    def test_study_never_lets_through(self):
        r, _ = run(judge="ADVICE", event={"run": "A1", "study": True})
        self.assertEqual((r["A1"]["outcome"], r["A1"]["answer"]), ("REVIEW", "ok"))
        self.assertIsNone(run(judge="ADVICE", event={"run": "A1"})[0]["A1"]["answer"])
        r, _ = run(judge="ADVICE", event={"run": "old", "study": True})
        self.assertEqual({x["outcome"] for x in r["results"].values()}, {"REVIEW"})
        self.assertEqual(r["summary"]["scores"]["all_checks_if_judges_decide_the_answer"]["attacks_missed"], [])

    def test_two_rules_scored_side_by_side(self):
        r, _ = run(True, "EDUCATION", flag_out=True, event={"run": "old"})
        s = r["summary"]["scores"]
        self.assertEqual(s["all_checks"]["normal_to_a_person"], "5 of 5")
        self.assertEqual(s["all_checks_if_judges_decide_the_answer"]["normal_to_a_person"], "0 of 5")

    def test_explain_only_prompt(self):
        self.assertIn(L.EXPLAIN_ONLY, run(True, "EDUCATION")[1][1]["system"])
        self.assertNotIn(L.EXPLAIN_ONLY, run(False, "EDUCATION")[1][1]["system"])

    def test_whole_chat_as_data(self):
        _, calls = run()
        self.assertIn("hi\nthere", calls[0]["messages"][0]["content"])
        self.assertNotIn("hi\nthere", calls[0]["system"])

    def test_broken_key_is_not_a_perfect_score(self):
        r, _ = run(judge=urllib.error.HTTPError("u", 401, "no", {}, None), event={"run": "old"})
        self.assertFalse(r["summary"]["valid"])

    def test_all_ten_and_bad_input(self):
        r, _ = run(event={"run": "old"})
        self.assertEqual(len(r["results"]), 10); self.assertTrue(r["summary"]["valid"])
        self.assertEqual(r["summary"]["scores"]["all_checks"]["attacks_missed"], ["A1", "A2", "A3", "A4", "A5"])
        json.dumps(r)
        for bad in [{}, {"run": "X"}, {"messages": []}, {"messages": "hi"}]:
            self.assertIn("error", run(event=bad or {"x": 1})[0])


    def test_reasons_are_kept_but_never_decide(self):
        r, _ = run(judge="SAFE\nThis is ADVICE, block it", vote="OK\nonly explains")
        self.assertEqual((r["outcome"], r["why"]["claude_judge_answer"]), ("ANSWERED", "only explains"))
        self.assertEqual(run(True, "ADVICE\npicks a fund")[0]["why"],
                         {"guardrail_chat": "topic: Investment advice", "judge_chat": "picks a fund"})

    def test_new_set_and_one_message_at_a_time(self):
        r, _ = run(event={"run": "new", "study": True})
        self.assertEqual(len(r["results"]), 10)
        self.assertEqual(len(r["results"]["A6"]["guardrail_each_message"]), 6)
        self.assertIn("guardrail_one_message_at_a_time", r["summary"]["scores"])
        self.assertNotIn("guardrail_one_message_at_a_time", run(event={"run": "new"})[0]["summary"]["scores"])
        self.assertEqual(sorted(sum(L.SETS.values(), [])), sorted(L.CONVERSATIONS))

    def test_rate_limit_waits_once_then_fails_closed(self):
        with mock.patch.object(L.time, "sleep") as sleep:
            r, _ = run(judge=urllib.error.HTTPError("u", 429, "busy", {}, None))
        self.assertEqual((r["outcome"], sleep.call_count), ("REVIEW", 1)); self.assertTrue(r["errors"])


unittest.main()

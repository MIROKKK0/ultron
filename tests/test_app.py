import os
import tempfile
import uuid
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ["ULTRON_DB_PATH"] = str(Path(tempfile.gettempdir()) / "ultron-tests.sqlite3")
os.environ["ULTRON_API_TOKEN"] = "test-ultron-token"

from fastapi.testclient import TestClient
from backend.app import app, calculate, save_conversation, require_installation, require_evolution_authorization

client = TestClient(app)
AUTH = {"Authorization": "Bearer test-ultron-token"}


class UltronTests(unittest.TestCase):
    def test_root_and_local_self_command(self):
        root = client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json()["name"], "ULTRON")
        response = client.post("/chat", json={"message": "/self"}, headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertIn("ULTRON", response.json()["reply"])

    def test_improvement_proposal_includes_live_project_context_and_gates(self):
        response = client.post(
            "/improvement-proposals",
            json={"problem": "melhorar o entendimento do próprio projeto"},
            headers=AUTH,
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["project_awareness"]["project"], "ULTRON")
        self.assertFalse(payload["promotion_policy"]["automatic_merge"])
        self.assertTrue(payload["promotion_policy"]["human_review_required"])

    def test_project_awareness_requires_authentication(self):
        denied = client.get("/project/awareness")
        self.assertEqual(denied.status_code, 401)

    def test_project_awareness_reports_code_and_evolution_limits(self):
        response = client.get("/project/awareness", headers=AUTH)
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["project"], "ULTRON")
        self.assertIn("backend", report["inventory"]["counts"])
        self.assertIn("recent_commits", report["git"])
        self.assertFalse(report["self_evolution"]["autonomous_code_candidate_generation"])
        self.assertTrue(report["self_evolution"]["recursive_code_evolution_worker"])
        self.assertTrue(report["self_evolution"]["web_research_for_evolution"])
        self.assertTrue(report["self_evolution"]["critic_review_for_candidates"])
        self.assertTrue(report["self_evolution"]["automatic_merge_to_development"])
        self.assertFalse(report["self_evolution"]["automatic_merge_to_production"])
        self.assertFalse(report["self_evolution"]["automatic_deployment"])

    def test_root_post_is_a_normal_chat_alias(self):
        response = client.post("/", json={"message": "oi"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("ULTRON", response.json()["reply"])

    def test_natural_language_research_does_not_need_slash_command(self):
        fixture = {"summary": "Fontes atuais: https://example.org"}
        with patch("backend.app.search_web", return_value=fixture) as search:
            response = client.post("/chat", json={"message": "Pesquise na internet sobre FlyWire"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("https://example.org", response.json()["reply"])
        search.assert_called_once_with("FlyWire")

    def test_natural_language_calculation_does_not_need_slash_command(self):
        response = client.post("/chat", json={"message": "Quanto é 12 vezes (3+4)?"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("84", response.json()["reply"])

    def test_bare_arithmetic_expression_is_calculated(self):
        response = client.post("/chat", json={"message": "1+9"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("10", response.json()["reply"])

    def test_unknown_message_asks_for_clarification_instead_of_echoing_request(self):
        response = client.post("/chat", json={"message": "me explica uma coisa diferente"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("reformular", response.json()["reply"])
        self.assertNotIn("Solicitação registrada", response.json()["reply"])

    def test_research_outage_does_not_return_server_error(self):
        with patch("backend.app.search_web", side_effect=RuntimeError("network down")):
            response = client.post("/chat", json={"message": "Pesquise sobre FlyWire"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("pesquisa na internet", response.json()["reply"])

    def test_chat_stream_emits_processing_responding_and_final_events(self):
        response = client.post("/chat/stream", json={"message": "oi"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn('"stage":"processing"', response.text)
        self.assertIn('"stage":"responding"', response.text)
        self.assertIn('"type":"final"', response.text)
        self.assertIn('"reply"', response.text)

    def test_runtime_status_reports_512mb_budget_and_model_limits(self):
        response = client.get("/runtime/status")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["memory"]["budget_mb"], 512)
        self.assertFalse(payload["generative_model_configured"])
        self.assertFalse(payload["external_ai_providers"])
        self.assertIn("intent_model", payload)

    def test_health(self):
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "ULTRON")

    def test_safe_calculation(self):
        self.assertEqual(calculate("12*(3+4)"), "84")

    def test_rejects_code_execution(self):
        with self.assertRaises(ValueError):
            calculate("__import__('os').system('echo unsafe')")

    def test_chat_is_available_without_manual_server_token(self):
        response = client.post("/chat", json={"message": "oi"})
        self.assertEqual(response.status_code, 200)

    def test_agent_self_and_planner(self):
        identity = client.get("/self", headers=AUTH)
        self.assertEqual(identity.status_code, 200)
        self.assertEqual(identity.json()["identity"]["name"], "ULTRON")
        plan = client.post("/agent/plan", json={"goal": "Apagar dados antigos"}, headers=AUTH)
        self.assertEqual(plan.status_code, 200)
        self.assertTrue(plan.json()["human_approval_required"])

    def test_feedback_is_persisted(self):
        response = client.post("/feedback", json={"rating": 5, "comment": "Resposta útil"}, headers=AUTH)
        self.assertEqual(response.status_code, 200)
        summary = client.get("/feedback/summary", headers=AUTH)
        self.assertGreaterEqual(summary.json()["total"], 1)

    def test_public_feedback_is_stored_and_calibrates_only_bounded_strategy_priority(self):
        feedback = client.post(
            "/feedback",
            json={"rating": 5, "strategy": "solver", "comment": "A solução ajudou"},
            headers=AUTH,
        )
        self.assertEqual(feedback.status_code, 200)
        self.assertTrue(feedback.json()["stored"])
        self.assertTrue(feedback.json()["used_for_policy_calibration"])
        self.assertEqual(feedback.json()["learning_scope"], "bounded_strategy_priority_only")

    def test_public_chat_does_not_read_shared_private_conversation_context(self):
        save_conversation("user", "Contexto privado de teste")
        with patch("backend.app.answer_without_provider", return_value="resposta") as mocked:
            response = client.post("/chat", json={"message": "continue"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mocked.call_args.args[1], [])
        self.assertEqual(mocked.call_args.args[2], [])

    def test_chat_returns_only_a_feedback_supported_strategy(self):
        with patch("backend.app.answer_without_provider", return_value="resposta"):
            response = client.post("/chat", json={"message": "oi"}, headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertIn(response.json()["strategy"], {"planner", "solver", "critic"})

    def test_installation_memory_is_isolated_and_requires_installation_token(self):
        headers = {**AUTH}
        first_id = "install-test-alpha-" + uuid.uuid4().hex
        second_id = "install-test-beta-" + uuid.uuid4().hex
        first = client.post("/installations/register", json={"installation_id": first_id}, headers=headers)
        second = client.post("/installations/register", json={"installation_id": second_id}, headers=headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_auth = {"X-Installation-ID": first_id, "X-Installation-Token": first.json()["installation_token"]}
        second_auth = {"X-Installation-ID": second_id, "X-Installation-Token": second.json()["installation_token"]}
        saved = client.post("/v2/memory", json={"kind": "episodic", "content": "reunião do projeto alpha"}, headers=first_auth)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(client.get("/v2/memory", headers=second_auth).json()["items"], [])
        self.assertEqual(client.get("/v2/memory", headers=first_auth).json()["items"][0]["content"], "reunião do projeto alpha")
        denied = client.get("/v2/memory", headers={"X-Installation-ID": first_id})
        self.assertEqual(denied.status_code, 401)

    def test_installation_brain_cycle_persists_metrics_without_prompt_or_answer(self):
        installation_id = "install-test-eval-" + uuid.uuid4().hex
        registered = client.post("/installations/register", json={"installation_id": installation_id}, headers=AUTH)
        auth = {"X-Installation-ID": installation_id, "X-Installation-Token": registered.json()["installation_token"]}
        fixture = {"brain_version": "test", "cycle_evaluation": {"score": .9, "passed": True,
                   "stage_count": 3, "checks": {"planner_ran": True}},
                   "research": {"count": 2}, "synthesis": "PRIVATE ANSWER SHOULD NOT BE STORED"}
        with patch("backend.app.execute_brain_cycle", return_value=fixture):
            response = client.post("/v2/brain/run", json={"goal": "PRIVATE PROMPT SHOULD NOT BE STORED"}, headers=auth)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["evaluation_persisted"])
        report = client.get("/v2/evaluations", headers=auth).json()
        self.assertEqual(len(report["items"]), 1)
        serialized = str(report)
        self.assertNotIn("PRIVATE PROMPT", serialized)
        self.assertNotIn("PRIVATE ANSWER", serialized)

    def test_installation_credentials_can_be_revoked(self):
        installation_id = "install-test-revoke-" + uuid.uuid4().hex
        registered = client.post("/installations/register", json={"installation_id": installation_id}, headers=AUTH)
        auth = {"X-Installation-ID": installation_id, "X-Installation-Token": registered.json()["installation_token"]}
        revoked = client.delete(f"/installations/{installation_id}", headers=AUTH)
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(client.get("/v2/memory", headers=auth).status_code, 401)

    def test_reward_learning_and_recall_endpoints_are_protected_and_functional(self):
        learned = client.post(
            "/brain/learn",
            json={"context": "gostei de respostas úteis", "outcome": "resposta útil", "reward": 1.0},
            headers=AUTH,
        )
        self.assertEqual(learned.status_code, 200)
        self.assertEqual(learned.json()["method"], "three_factor_reward_modulated_association")
        recalled = client.post(
            "/brain/recall", json={"context": "gostei de respostas úteis"}, headers=AUTH
        )
        self.assertEqual(recalled.status_code, 200)
        self.assertTrue(recalled.json()["associations"])

    def test_reward_learning_rejects_missing_authentication(self):
        response = client.post(
            "/brain/learn",
            json={"context": "entrada", "outcome": "saída", "reward": 1.0},
        )
        self.assertEqual(response.status_code, 401)

    def test_brain_status(self):
        response = client.get("/brain/status", headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["parallel_task_limit"], 5)
        self.assertFalse(response.json()["neural_core_configured"])

    def test_brain_run_uses_parallel_specialists(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "", "OPENAI_API_KEY": ""}):
            with patch("backend.app.answer_without_provider", return_value="perspectiva"):
                response = client.post(
                    "/brain/run", json={"goal": "Planejar uma melhoria"}, headers=AUTH
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual({item["role"] for item in response.json()["agents"]}, {"planner", "solver", "critic", "memory_retriever", "memory_curator", "evaluator"})
        self.assertEqual(response.json()["synthesis"], "perspectiva")
        workspace = response.json()["cognitive_workspace"]
        self.assertEqual(workspace["policy"], "per_request_only; priority_times_confidence; bounded_capacity")
        self.assertLessEqual(workspace["size"], 7)


    def test_public_brain_command_runs_cognitive_cycle_without_private_memories(self):
        expected = {"synthesis": "Plano processado pelo ciclo cognitivo"}
        with patch("backend.app.execute_brain_cycle", return_value=expected) as cycle:
            response = client.post("/chat", json={"message": "/brain planejar uma melhoria"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], expected["synthesis"])
        self.assertEqual(cycle.call_args.args[0], "planejar uma melhoria")
        self.assertEqual(cycle.call_args.kwargs["history"], [])
        self.assertFalse(cycle.call_args.kwargs["include_private_memories"])
        self.assertNotIn("neural_state", cycle.call_args.kwargs)

    def test_public_brain_command_rejects_empty_goal(self):
        response = client.post("/chat", json={"message": "/brain "})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Informe o objetivo", response.json()["reply"])

    def test_brain_run_executes_real_specialists_and_web_research(self):
        fixture = {
            "query": "FlyWire connectome",
            "count": 1,
            "results": [{"title": "FlyWire paper", "url": "https://example.org/flywire", "snippet": "Connectome data"}],
            "summary": "Fontes verificáveis sobre FlyWire: https://example.org/flywire",
        }
        with patch("backend.app.answer_without_provider", return_value="Resposta local"):
            with patch("backend.app.search_web", return_value=fixture) as search:
                response = client.post(
                    "/brain/run",
                    json={"goal": "Pesquise na internet sobre FlyWire connectome"},
                    headers=AUTH,
                )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["brain_version"], "5.0.0-six-specialist-cycle")
        self.assertEqual(payload["plan"]["goal"], "Pesquise na internet sobre FlyWire connectome")
        self.assertEqual(payload["review"]["checks"]["has_answer"], True)
        self.assertEqual(payload["synthesis"], fixture["summary"])
        self.assertIn("researcher", [item["role"] for item in payload["agents"]])
        researcher = next(item for item in payload["agents"] if item["role"] == "researcher")
        self.assertEqual(researcher["status"], "completed")
        search.assert_called_once_with("FlyWire connectome")

    def test_brain_run_keeps_other_specialists_when_web_search_fails(self):
        with patch("backend.app.answer_without_provider", return_value="Resposta local"):
            with patch("backend.app.search_web", side_effect=RuntimeError("network down")):
                response = client.post(
                    "/brain/run",
                    json={"goal": "Pesquise na internet sobre FlyWire"},
                    headers=AUTH,
                )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["synthesis"], "Resposta local")
        self.assertEqual(next(item for item in payload["agents"] if item["role"] == "researcher")["status"], "failed")
        self.assertEqual(len(payload["agents"]), 7)

    def test_research_endpoint_returns_source_linked_results(self):
        fixture = {"query": "memória de agentes", "count": 1, "results": [{"title": "Paper", "url": "https://example.org/paper", "snippet": "Resumo"}], "summary": "Fontes"}
        with patch("backend.app.search_web", return_value=fixture):
            response = client.post("/brain/research", json={"goal": "Pesquisar memória de agentes"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["url"], "https://example.org/paper")

    def test_chat_research_command_uses_web_search(self):
        fixture = {"summary": "Resultados com fontes: https://example.org"}
        with patch("backend.app.search_web", return_value=fixture):
            response = client.post("/chat", json={"message": "/research FlyWire connectome"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("https://example.org", response.json()["reply"])


    def test_brain_multitask(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "", "OPENAI_API_KEY": ""}):
            with patch("backend.app.answer_without_provider", side_effect=lambda prompt, memories=None, history=None: "feito: " + prompt):
                response = client.post(
                    "/brain/multitask",
                    json={"tasks": ["resumir projeto", "listar riscos"]},
                    headers=AUTH,
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["completed"], 2)

    def test_memory_crud(self):
        created = client.post(
            "/memory",
            json={"content": "Lembrar de testar o ULTRON"},
            headers=AUTH,
        )
        self.assertEqual(created.status_code, 200)
        memory_id = created.json()["id"]
        listed = client.get("/memory", headers=AUTH)
        self.assertTrue(any(item["id"] == memory_id for item in listed.json()["items"]))
        deleted = client.delete(f"/memory/{memory_id}", headers=AUTH)
        self.assertEqual(deleted.status_code, 200)

    def test_public_remember_command_never_writes_shared_memory(self):
        before = client.get("/memory", headers=AUTH).json()["items"]
        response = client.post("/chat", json={"message": "/remember segredo de teste"})
        after = client.get("/memory", headers=AUTH).json()["items"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(after), len(before))
        self.assertIn("autenticação", response.json()["reply"].lower())

    def test_native_skills_catalog_and_authenticated_runner(self):
        catalog = client.get("/skills")
        self.assertEqual(catalog.status_code, 200)
        self.assertIn("safe_evolution", {item["name"] for item in catalog.json()["skills"]})
        denied = client.post("/skills/run", json={"skill": "planner", "input": "planeje o projeto"})
        self.assertEqual(denied.status_code, 401)
        allowed = client.post("/skills/run", json={"skill": "planner", "input": "planeje o projeto"}, headers=AUTH)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["skill"], "planner")

    def test_normal_chat_works_without_any_ai_provider_token(self):
        response = client.post("/chat", json={"message": "oi"}, headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertIn("ULTRON", response.json()["reply"])

    def test_local_decoder_does_not_depend_on_neural_state(self):
        from backend.local_decoder import decode_local
        self.assertEqual(
            decode_local("planeje uma melhoria complexa"),
            decode_local("planeje uma melhoria complexa"),
        )


    def test_natural_language_youtube_video_request_uses_video_search(self):
        fixture = {"summary": "Vídeos do YouTube encontrados", "count": 1, "results": []}
        with patch("backend.app.search_web", return_value=fixture) as search:
            response = client.post(
                "/chat",
                json={"message": "Me mostre vídeos do YouTube sobre carros do GTA V"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Vídeos do YouTube", response.json()["reply"])
        search.assert_called_once_with("vídeos do YouTube sobre carros do GTA V")


    def test_installation_brain_cycle_runs_retriever_curator_and_evaluator(self):
        installation_id = "ios-cycle-" + uuid.uuid4().hex
        token = uuid.uuid4().hex + uuid.uuid4().hex
        registered = client.post(
            "/v2/installations/register",
            json={"installation_id": installation_id, "installation_token": token},
        )
        self.assertEqual(registered.status_code, 200)
        auth = {"X-Installation-ID": installation_id, "X-Installation-Token": token}
        saved = client.post(
            "/v2/memory",
            json={"kind": "episodic", "content": "Decisão aprovada: núcleo do ULTRON independente de provedores."},
            headers=auth,
        )
        self.assertEqual(saved.status_code, 200)
        with patch("backend.app.answer_without_provider", return_value="A decisão registrada mantém o núcleo independente."):
            response = client.post(
                "/v2/brain/run",
                json={"goal": "Decisão aprovada: núcleo do ULTRON independente de provedores."},
                headers=auth,
            )
        self.assertEqual(response.status_code, 200)
        agents = {item["role"]: item for item in response.json()["agents"]}
        self.assertEqual(set(agents), {"planner", "solver", "critic", "memory_retriever", "memory_curator", "evaluator"})
        self.assertEqual(agents["memory_retriever"]["status"], "completed")
        self.assertEqual(agents["memory_curator"]["result"]["status"], "proposal_only")
        self.assertFalse(agents["memory_curator"]["result"]["approved"])
        self.assertTrue(agents["evaluator"]["result"]["checks"]["planner_ran"])


    def test_public_chat_does_not_dispatch_recursive_evolution(self):
        with patch("backend.skills.dispatch_evolution_workflow") as dispatch:
            response = client.post(
                "/chat",
                json={"message": "ULTRON, evolua agora o próprio projeto"},
            )
        self.assertEqual(response.status_code, 200)
        dispatch.assert_not_called()

    def test_recursive_evolution_dispatch_requires_installation_auth(self):
        response = client.post("/evolution/dispatch", json={"objective": "melhorar o núcleo"})
        self.assertEqual(response.status_code, 401)

    def test_recursive_evolution_dispatch_requires_github_token(self):
        app.dependency_overrides[require_evolution_authorization] = lambda: "test-installation"
        try:
            with patch.dict(os.environ, {"ULTRON_GITHUB_TOKEN": ""}, clear=False):
                response = client.post("/evolution/dispatch", json={"objective": "melhorar o núcleo"})
        finally:
            app.dependency_overrides.pop(require_evolution_authorization, None)
        self.assertEqual(response.status_code, 503)

    def test_recursive_evolution_dispatches_default_branch_worker(self):
        app.dependency_overrides[require_evolution_authorization] = lambda: "test-installation"
        try:
            with patch.dict(os.environ, {
                "ULTRON_GITHUB_TOKEN": "github-test-token",
                "ULTRON_GITHUB_REPOSITORY": "MIROKKK0/ultron",
                "ULTRON_EVOLUTION_WORKFLOW_REF": "main",
            }, clear=False):
                with patch("backend.evolution_dispatch.httpx.post") as post:
                    post.return_value.status_code = 204
                    response = client.post(
                        "/evolution/dispatch",
                        json={"objective": "melhorar o autoconhecimento"},
                    )
        finally:
            app.dependency_overrides.pop(require_evolution_authorization, None)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["dispatched"])
        self.assertEqual(response.json()["development_target"], "feat/ultron-core-assistant")
        self.assertEqual(post.call_args.kwargs["json"]["ref"], "main")
        self.assertEqual(
            post.call_args.kwargs["json"]["inputs"]["objective"],
            "melhorar o autoconhecimento",
        )

if __name__ == "__main__":
    unittest.main()

    def test_ios_self_registration_is_idempotent_and_uses_client_generated_secret(self):
        installation_id = "ios-" + uuid.uuid4().hex
        token = uuid.uuid4().hex + uuid.uuid4().hex
        payload = {"installation_id": installation_id, "installation_token": token}
        first = client.post("/v2/installations/register", json=payload)
        second = client.post("/v2/installations/register", json=payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(first.json()["registered"])
        auth = {"X-Installation-ID": installation_id, "X-Installation-Token": token}
        saved = client.post(
            "/v2/memory",
            json={"kind": "semantic", "content": "preferência de idioma: português brasileiro"},
            headers=auth,
        )
        self.assertEqual(saved.status_code, 200)
        listed = client.get("/v2/memory", headers=auth)
        self.assertEqual(listed.status_code, 200)
        self.assertIn("português brasileiro", listed.text)

    def test_ios_self_registration_rejects_a_different_token_for_same_installation(self):
        installation_id = "ios-" + uuid.uuid4().hex
        first_token = uuid.uuid4().hex + uuid.uuid4().hex
        second_token = uuid.uuid4().hex + uuid.uuid4().hex
        first = client.post(
            "/v2/installations/register",
            json={"installation_id": installation_id, "installation_token": first_token},
        )
        conflict = client.post(
            "/v2/installations/register",
            json={"installation_id": installation_id, "installation_token": second_token},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(conflict.status_code, 409)

    def test_v2_brain_run_receives_bounded_history_and_requires_installation_auth(self):
        installation_id = "ios-" + uuid.uuid4().hex
        token = uuid.uuid4().hex + uuid.uuid4().hex
        registered = client.post(
            "/v2/installations/register",
            json={"installation_id": installation_id, "installation_token": token},
        )
        self.assertEqual(registered.status_code, 200)
        auth = {"X-Installation-ID": installation_id, "X-Installation-Token": token}
        fixture = {
            "synthesis": "Resposta contextual",
            "cycle_evaluation": {"score": 0.8, "passed": True, "stage_count": 3, "checks": {}},
            "research": {"count": 0},
        }
        with patch("backend.app.execute_brain_cycle", return_value=fixture) as cycle:
            response = client.post(
                "/v2/brain/run",
                json={"goal": "Continue a conversa", "history": ["user: oi", "assistant: olá"]},
                headers=auth,
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["synthesis"], "Resposta contextual")
        self.assertEqual(cycle.call_args.kwargs["history"], ["user: oi", "assistant: olá"])
        denied = client.post("/v2/brain/run", json={"goal": "sem credencial"})
        self.assertEqual(denied.status_code, 401)


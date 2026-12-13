import os
import unittest
from unittest.mock import patch

import agent


class GroqModelEnvTests(unittest.TestCase):
    def test_default_model_when_env_unset(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GROQ_MODEL", None)
            self.assertEqual(agent.get_groq_model(), "openai/gpt-oss-120b")

    def test_groq_model_env_overrides_default(self):
        with patch.dict(os.environ, {"GROQ_MODEL": "openai/gpt-oss-20b"}):
            self.assertEqual(agent.get_groq_model(), "openai/gpt-oss-20b")

    def test_create_agent_uses_env_model(self):
        with patch.dict(
            os.environ,
            {"GROQ_MODEL": "openai/gpt-oss-20b", "GROQ_API_KEY": "test-key"},
        ):
            with (
                patch("agent.ChatGroq") as chat,
                patch("agent.create_react_agent", return_value="agent"),
                patch("agent.MemorySaver"),
            ):
                agent.create_agent()
        self.assertEqual(chat.call_args.kwargs["model"], "openai/gpt-oss-20b")


if __name__ == "__main__":
    unittest.main()

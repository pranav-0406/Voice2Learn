"""Exercise the connector as a separate process using the official MCP client."""
import sys
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class TestConnector(unittest.IsolatedAsyncioTestCase):
    async def test_session(self):
        script = Path(__file__).with_name("voice2learn.py").resolve()
        params = StdioServerParameters(command=sys.executable, args=["-B", str(script)])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            self.assertEqual({tool.name for tool in tools},
                             {"search_syllabus", "get_lesson", "check_curriculum_links"})
            self.assertTrue(all(t.annotations.read_only_hint for t in tools))

            async def call(name, **args):
                result = await client.call_tool(name, args)
                self.assertFalse(result.is_error, result.content)
                return result.structured_content

            report = await call("check_curriculum_links")
            self.assertEqual(report, {"chapters": 24, "lessons": 24, "broken_chapters": [],
                                      "unlinked_lessons": [], "duplicate_lesson_ids": 0,
                                      "reused_links": 0})
            result = await call("search_syllabus", query="SEA Turtles", subject="english", limit=1)
            ref, = result["matches"]
            self.assertEqual(ref["lesson_id"], "english-sea-turtles")
            lesson = await call("get_lesson", lesson_id=ref["lesson_id"])
            self.assertTrue(lesson["content"]["summary"])
            self.assertTrue(lesson["textbook_pages"])
            self.assertNotIn("accepted_answers", str(lesson))
            self.assertNotIn("quiz_ready_facts", lesson["content"])
            ids = set()
            for subject in ("english", "mathematics", "science", "social_science"):
                refs = await call("search_syllabus", query=subject, subject=subject, limit=24)
                for row in refs["matches"]:
                    ids.add(row["lesson_id"])
                    full = await call("get_lesson", lesson_id=row["lesson_id"])
                    self.assertEqual(full["subject"], subject)
                    self.assertTrue(full["content"]["summary"])
            self.assertEqual(len(ids), 24)
            for query in ("   ", "exoplanetzz", "turtles"):
                self.assertEqual((await call("search_syllabus", query=query,
                                             subject="mathematics"))["matches"], [])
            self.assertEqual(await call("get_lesson", lesson_id="../../.env"), {"found": False})
            invalid = await client.call_tool("search_syllabus", {"query": "sea", "limit": 100})
            self.assertTrue(invalid.is_error)


if __name__ == "__main__":
    unittest.main()

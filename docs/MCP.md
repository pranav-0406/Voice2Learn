# Voice2Learn curriculum connector

This optional developer tool serves the bundled Class 6 lessons over MCP standard input and output. The learner app runs independently. There is no listening port, database connection, microphone access or cloud dependency in the server. An external client may share tool results with its model provider. Keep learner details out of requests.

## Try it locally

Run from the repository root with Python 3.13 and MCP 2.3.0. If the SDK is already installed, run `python -B tools/mcp/test_stdio.py` directly. For an isolated installation, use PowerShell with internet access for the package download.

```powershell
python -m venv tools/mcp/.venv
tools/mcp/.venv/Scripts/python.exe -m pip install -r tools/mcp/requirements.txt
tools/mcp/.venv/Scripts/python.exe -B tools/mcp/test_stdio.py
```

The test launches a subprocess using the official client, initializes the session, lists all three tools, audits the links, reads all 24 lessons and tries invalid inputs. A rejected limit of 100 is expected. A passing test verifies the local protocol only.

## Optional client configuration

For a client supporting JSON stdio servers, merge the entry below into its existing configuration after substituting the absolute paths for the trusted checkout and interpreter. Use the interpreter that passed the test. No client is configured automatically.

```json
{
  "mcpServers": {
    "voice2learn": {
      "command": "C:/path/to/Voice2Learn/tools/mcp/.venv/Scripts/python.exe",
      "args": ["-B", "C:/path/to/Voice2Learn/tools/mcp/voice2learn.py"]
    }
  }
}
```

Equivalent TOML for a client using an `mcp_servers` table follows.

```toml
[mcp_servers.voice2learn]
command = "C:/path/to/Voice2Learn/tools/mcp/.venv/Scripts/python.exe"
args = ["-B", "C:/path/to/Voice2Learn/tools/mcp/voice2learn.py"]
```

## What to ask

- `search_syllabus(query="sea turtles", subject="english")` looks for all keywords in a single lesson, ranks title and topic matches first and returns up to five references by default. The limit is 1–24. Optional subjects are `english`, `mathematics`, `science` and `social_science`. Search uses exact words, so try fewer keywords for a missing result.
- `get_lesson(lesson_id="english-sea-turtles")` returns the summary, key points, vocabulary and activity with the chapter and textbook page range. Unknown IDs return `found=false`. The page range is the chapter locator supplied by the project. It does not prove that each statement has been verified.
- `check_curriculum_links()` reports missing, duplicated, reused and cross-subject links. It checks the bundled catalog, without checking the installed database or speech stack.

The tools load `backend/app/db/seed.py` and `backend/app/db/curriculum_seed.py` on startup. Restart the connector after editing either file. The connector excludes separate summary-only material, quiz answers, drafts and student records. It cannot grade, submit, navigate or change progress.

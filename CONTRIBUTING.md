# Contributing to RelayForge

Thanks for your interest in RelayForge!

## Local Development Setup

RelayForge requires Docker, Docker Compose, and Python 3.11+.

1. **Start infrastructure:**
   ```bash
   docker compose up -d
   ```

2. **Setup virtual environment:**
   ```bash
   python -m venv myenv
   source myenv/bin/activate  # Or myenv\Scripts\activate on Windows
   pip install -r requirements.txt
   ```

3. **Database setup:**
   ```bash
   alembic upgrade head
   python -m scripts.seed
   ```

4. **Running the stack (4 terminals required):**
   - Terminal 1: `uvicorn app.main:app --reload`
   - Terminal 2: `python -u -m app.relay`
   - Terminal 3: `python -u -m app.worker --id worker-1`
   - Terminal 4: `python -u -m app.reaper`

## Pull Request Etiquette

- Keep pull requests focused on a single topic.
- Include tests for new features or bug fixes.
- Ensure the code follows the existing style.
- Link the PR to a relevant issue.

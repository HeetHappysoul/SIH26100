# The full BidLens page in one box. It needs no key: the samples are saved real runs.
FROM python:3.13-slim

WORKDIR /app
RUN pip install --no-cache-dir uv==0.12.22
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH="/app/.venv/bin:$PATH"

# Libraries first. Docker reuses this slow layer until uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY README.md ./
COPY .streamlit ./.streamlit
COPY src ./src
RUN uv sync --locked --no-dev --no-cache

# Run as a normal user, not as root. It may write only to these two folders.
RUN useradd --no-create-home bidlens && mkdir data var && chown bidlens data var
USER bidlens
# Make the synthetic bidders now, so the page starts faster.
RUN python -m bidlens build-world

EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8501/_stcore/health', timeout=4)"]
CMD ["python", "-m", "streamlit", "run", "src/bidlens/web/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]

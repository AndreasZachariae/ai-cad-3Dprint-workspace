# Dev container for ai-cad-3Dprint-workspace (spec §6).
#
# Base: official devcontainers Python image (Debian bookworm, Python 3.12).
# Node LTS and Claude Code are added as devcontainer features (devcontainer.json).
# Derived from the Anthropic reference devcontainer
# (anthropics/claude-code/.devcontainer @ d945a61), minus the firewall.

# uv is copied from its official image, pinned (see docs/decisions.md).
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM mcr.microsoft.com/devcontainers/python:3.12-bookworm

ARG USERNAME=vscode

ENV DEBIAN_FRONTEND=noninteractive

# Headless OCP/VTK rendering (Mesa software GL, EGL, OSMesa, Xvfb), fonts,
# git tooling, jq, tzdata (TZ is set in devcontainer.json). The libnss3 ... libglib2.0-0
# line is what headless Chromium links against (Playwright browser tests of the web
# UI, M7); the browser itself is not part of the image. The photo and mesh packages
# (opencv-python-headless, pillow-heif, pypdfium2, manifold3d, rtree) bring their own
# libraries in their wheels: no system package (checked with ldd, D-063).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 libgl1-mesa-dri libegl1 libglu1-mesa libosmesa6 \
        libx11-6 libxext6 libxrender1 libxi6 libxcursor1 libxft2 libxinerama1 libxkbcommon0 \
        libfontconfig1 libfreetype6 fonts-dejavu-core \
        libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 libdbus-1-3 \
        libdrm2 libgbm1 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libasound2 libglib2.0-0 \
        xvfb xauth \
        git git-lfs jq tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /uvx /usr/local/bin/

# Python environment lives in the image (fast startup); the repo is the uv project.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    VIRTUAL_ENV=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=python3.12 \
    PATH=/opt/venv/bin:$PATH \
    CAD_WORKSPACE_CONTAINER=1 \
    PYTHONUNBUFFERED=1

# Directories that are owned by the remote user: venv, ~/.claude and
# ~/.vscode-server/extensions (volume mount points, so the volumes inherit the ownership; the
# parent ~/.vscode-server must be writable for the VS Code server itself), shell history (volume).
RUN install -d -o ${USERNAME} -g ${USERNAME} /opt/venv /commandhistory \
        /home/${USERNAME}/.claude /home/${USERNAME}/.vscode-server \
        /home/${USERNAME}/.vscode-server/extensions \
    && touch /commandhistory/.bash_history /commandhistory/.zsh_history \
    && chown ${USERNAME}:${USERNAME} /commandhistory/.bash_history /commandhistory/.zsh_history \
    && echo 'export HISTFILE=/commandhistory/.bash_history PROMPT_COMMAND="history -a; ${PROMPT_COMMAND:-}"' >> /home/${USERNAME}/.bashrc \
    && echo 'export HISTFILE=/commandhistory/.zsh_history; setopt INC_APPEND_HISTORY' >> /home/${USERNAME}/.zshrc

USER ${USERNAME}

# Pre-install the locked dependencies into the image when uv.lock exists.
# (The project itself is installed editable by post-create.sh.)
COPY --chown=${USERNAME}:${USERNAME} pyproject.toml uv.lock* /tmp/cad-deps/
RUN uv venv --allow-existing /opt/venv \
    && cd /tmp/cad-deps \
    && if [ -f uv.lock ]; then \
         uv sync --frozen --no-install-project --no-cache; \
       else \
         echo "uv.lock not found: dependencies will be resolved by post-create.sh"; \
       fi

USER root

# The configuration this image was built from. `cad doctor` compares it with the workspace,
# so "does this container need a rebuild?" has an answer (D-063). Last, so that a change
# here rebuilds only this layer. The build context holds only what .dockerignore lets in.
COPY .devcontainer/Dockerfile .devcontainer/devcontainer.json /etc/cad-container/

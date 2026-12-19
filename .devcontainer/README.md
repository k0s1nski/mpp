# Dev container

Python 3.11 with uv, Node 20 with Playwright (Chromium), and Docker in
Docker for `make up`. Open the repository in VS Code and choose
"Reopen in Container", or use any tool that reads `devcontainer.json`.

`post-create.sh` installs the backend environment and the frontend
dependencies. Secrets and `samples/` are not copied into the image; mount
`secrets/` yourself if you run the full stack.

<img src="docs/html/imgs/vantage_logo2.png" alt="Vantage.ai" width="50">


## Your all-in-one llm rag and graphrag toolkit for poc's, incentives, demo's.
### Welcome to Vantage
An enterprise platform for building agents that answer from your own content — and for proving they answer well.

Vantage assembles four things into a working agent. Knowledge is your content, connected and indexed. AI Providers are the models that read and write. Agent Builder wires them together on a canvas. The Optimizer tells you whether the result is any good.

They are built in that order, and each step is short once the one before it is done. Connect a system and register a data source, run a pipeline to index it, register a model, then assemble the agent and try it in the Playground.

The one rule worth carrying into all of it: what an agent can retrieve is decided by the pipeline kind you indexed with and the retriever you wired, and what any given person sees is narrowed further by their clearance and collection grants.

### Ingest Data
https://github.com/user-attachments/assets/d2ed0b7c-268d-4bcf-bdb3-aaf2adf958f7

### Setup Agent
https://github.com/user-attachments/assets/09eb7d75-8c01-4e92-87d9-8dcb563fe909

### User Mode
https://github.com/user-attachments/assets/72579114-9809-4cbe-a57c-0e5a834333cd

## Getting started - prepped image

### bash
```bash
# 1.
mkdir -p vantage-ai && \
cd vantage-ai && \
curl -L -O https://raw.githubusercontent.com/theunisjohn/vantage-ai/main/docker-compose.yml && \
curl -L -o env_example https://raw.githubusercontent.com/theunisjohn/vantage-ai/main/env_example && \
cp env_example .env

# 2.
''' 
==> fill your passwords in .env 
'''

# 3.
docker compose up
```

### Powershell
```powershell
# 1
mkdir vantage-ai
Set-Location vantage-ai
curl.exe -L -o docker-compose.yml https://raw.githubusercontent.com/theunisjohn/vantage-ai/main/docker-compose.yml 
curl.exe -L -o env_example https://raw.githubusercontent.com/theunisjohn/vantage-ai/main/env_example
Copy-Item env_example .env

# 2.
''' 
==> fill your passwords in .env 
'''

# 3.
docker compose up
```


## Build your own
In case you want a customized config.<br>
Clone the repo, create a .env from env_example and use the docker-compose-build.yml

```shell
docker compose -f docker-compose-build.yml up --build
```


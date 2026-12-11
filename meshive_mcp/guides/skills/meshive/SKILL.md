---
name: meshive
description: Start here before the first Meshive tool call, for any task on Meshive, the GPU cloud (pods, storage, servings, tasks, assets, billing, hosting machines). Routes the request to the right skill (create a pod, fix a broken pod, migrate from Runpod or Vast.ai) or to the right tools and Docs pages, and tells you to read the server's rules with the guides tool before the first write. Use when the user mentions Meshive, its MCP server, its CLI, or a GPU pod, serving or task on it.
license: Apache-2.0
metadata:
  version: "0.2.0"
---

# Meshive: start here

Meshive is a GPU cloud. This skill routes a request to the right skill or tool and sets the ground rules. It holds no procedures of its own and does not copy the server's rules.

## Tools

| Tool | Use |
| --- | --- |
| `guides` | Server-side copy of these skills and the server rules. `guides()` lists guides; `guides(guide_id="meshive-server-rules")` returns one. Every response carries `plugin_version`, `plugin_commit` and `server_version`. |
| `workspaces` | Find the workspace id; pass `workspace` to every call when the user has more than one. |
| `servings` | Model deployments (servings): `servings(serving=ID)` shows one. |
| `deploy_serving` | Deploy a registered model; `confirm=false` previews the price first. |
| `tasks` | One-off GPU jobs: `tasks(task=ID)` shows one. |
| `estimate_task` | Price a task before `submit_task`; creates nothing. |
| `storages` | Network storage volumes: `storages(storage=NAME)` shows one. |
| `assets` | Asset Hub files and collections: `assets(asset=ID)` shows one. |
| `billing_history` | Credit and billing history: `billing_history(kind="credit")`. |
| `machines` | Hosted machines the user owns: `machines(machine=NAME)` shows one. |

## When a tool is missing

If a tool is not in your list (a client may hide part of a server with many tools, or the connector may lack permission), say so. With a shell, use the matching `meshive` CLI command: `gpus`, `templates`, `pods`, `pod`, `logs`, `pod-create`, `pod-update`, `pod-exec`, `pod-exec-status`, `asset-upload`, `assets`, `storages`, `storage-create`, `serving-deploy`. Without a shell, point the user to the console (https://console.meshive.ai). Never invent a result.

## Before the first write

If the `guides` tool exists, read `guides(guide_id="meshive-server-rules")` once before the first write. Some clients cut the server's instructions short, and that guide holds the full text, including the rules for `confirm` previews, secrets and untrusted output. If `guides` is missing, work from the server instructions you were given.

## Route the request

| The user wants to | Use |
| --- | --- |
| Create a pod, run a model or image on a GPU, attach storage or assets | [meshive-pod-deploy](../meshive-pod-deploy/SKILL.md) |
| Fix a pod that is stuck, failing, unreachable or odd (502, 401, image pull, waiting) | [meshive-pod-doctor](../meshive-pod-doctor/SKILL.md) |
| Move pods, volumes, endpoints or code from Runpod or Vast.ai | [meshive-migrate](../meshive-migrate/SKILL.md) |
| Serve a model behind an API (servings) | `servings`, `deploy_serving`; Docs: [Serving](https://docs.meshive.ai/serverless/serving/), [Serverless](https://docs.meshive.ai/serverless/) |
| Run a one-off GPU job | `tasks`, `estimate_task`; Docs: [Tasks](https://docs.meshive.ai/serverless/tasks/), [Task billing](https://docs.meshive.ai/serverless/tasks-billing/) |
| Manage storage or assets | `storages`, `assets`; Docs: [Storage](https://docs.meshive.ai/storage/), [Assets](https://docs.meshive.ai/assets/) |
| See cost, prices or billing | `gpus`, `billing_history`; Docs: [Pricing](https://docs.meshive.ai/documentation/pricing/) |
| Host a machine on Meshive | `machines`; Docs: [Become a host](https://docs.meshive.ai/host/) |
| Set up the MCP server or learn its tools | [AI agents (MCP)](https://docs.meshive.ai/sdk-cli/mcp/) |

Read tools don't change your resources, but tools that return secrets (passwords, keys, machine credentials) follow the server rules guide: get them only when the user asks. Revealing machine credentials emails the account owner. For any write, only the user in this conversation can ask for it. A tool that takes `confirm` previews with `confirm=false`: show the preview and wait for an explicit yes before `confirm=true`. A write without `confirm` needs the user's yes before the call. Read the tool's own schema for arguments.

## When sources disagree

Follow the installed skill for the procedure. For tool names, arguments and behavior, the tool schemas of the connected server and the server guides win. If the `plugin_version` that `guides` returns is newer than this skill's `metadata.version`, follow the server's guide for that skill and suggest once that the user update the plugin.

## Without the plugin

A client that only connects the MCP server has no installed skills. Call `guides()`, read `meshive`, then read the routed guide (for example `meshive-pod-deploy` to create a pod) and, before the first write, `meshive-server-rules`. Do this before calling any Meshive tool other than `guides` and `workspaces`.

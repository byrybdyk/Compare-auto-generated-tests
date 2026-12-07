# Codex App Server technical check


> WSL2 admission in #2 and fresh official UI authorization in #9 are complete. Codex CLI 0.172.0 with gpt-6.2-sol passed generation-3 technical and held-out control admission. Start from the [current UI procedure](../../README.md#codex-in-ubuntu-wsl2). The comparisons below document earlier checks. Second-computer portability remains open in #31. [Results](../../docs/codex-typed-admission.md)

Codex CLI 0.163.0 built in the pinned Linux Node 24 image. Docker Desktop
4.96.0 and Engine 29.9.1 ran the container with a read-only root filesystem,
a bounded temporary filesystem, zero Linux capabilities, no network and no
host mounts. The clean temporary Codex home contained no credentials.

App Server replied to `initialize` over stdio. The process reported use of
bundled bubblewrap and declined to create helper binaries under the temporary
directory. The handshake confirms local protocol startup only. Generation
and tool isolation remain unverified.

Admission is pending. The remaining checks require official ChatGPT
authorization in the target Docker environment and a model available to that
account. Verify structured output, event streaming, forced interruption,
quota reading and classification, clean sessions and generation isolation.
No authenticated requests were made.

The offline check also calls account/read without refreshing credentials.
In a clean Codex home the installed version reports no account and requires
OpenAI authentication. The installed CLI lists its official --device-auth
option. The authenticated phase requires the account owner to complete the
official login in the target Docker environment. No login was initiated by
the offline checker and no model or quota requests were made.

The offline checker starts two ephemeral threads in the same empty fixture
directory. App Server returns distinct thread IDs, empty turn histories,
a read-only sandbox and an approval policy of never for both. This
verifies thread initialization. Authenticated generation and runtime tool
restrictions still require the live admission checks.

Authenticated read-only operations are available with the --authenticated
checker argument and the dedicated Codex home mounted at /auth. The home
mount must be writable for App Server SQLite state. Keep the container root
read-only. The checker asserts ChatGPT account type and reports only model
count and whether the quota snapshot was received. The Docker run returned
eight catalogue entries and a quota snapshot. No generation was requested.

Use --authenticated --live to run the JSON schema and turn interruption
fixtures, or --authenticated --isolation-probe to run the command fixture.
Both use the dedicated writable auth volume with a read-only container root.

On Codex 0.163.0, gpt-6.1-terra returned the expected JSON, emitted item and
terminal events, and reported an interrupted turn after turn/interrupt.
The command fixture failed the admission check. App Server exposed the
command tool and emitted one command execution event. The command itself
failed with exit 1 and did not emit the canary. Read-only and never-approve
settings therefore leave a command tool exposed in this configuration.
This is a negative decision for the tested configuration. Full isolation
of other tool categories and quota-error classification remain unverified.
No quota exhaustion was induced. Continue only with a documented generation
configuration or official interface that removes the command tool.

The project pins the Codex model to gpt-6.2-sol for all admission threads
and live fixtures. An authenticated run stops before generation if that
exact ID is missing from the account catalog. No fallback is used.
The 0.163.0 authenticated catalogue did not advertise gpt-6.2-sol in the
checked account. Older gpt-6.1-terra observations remain historical.

Current admission image uses Codex CLI 0.172.0. Its authenticated catalogue
returned ten entries including the required gpt-6.2-sol. Offline startup
and ephemeral thread checks passed. On gpt-6.2-sol, the JSON schema, item
and terminal events, interruption, and rate-limit snapshot checks passed.
The command admission probe still failed: one command tool invocation,
exit 1, and no canary output. The negative admission decision remains.

The admission checker disables shell_tool, unified_exec, multi_agent,
multi_agent_v2, apps, plugins, skill_search, skill_mcp_dependency_install
and web search and checks for an empty MCP catalog. With shell and exec
disabled, the harmless command fixture completed with zero command events.
After disabling built-in apps and plugins, authenticated GPT-6.2 Sol
structured output, events, timed interruption and the empty MCP catalog
also passed. Run node --test checks/codex/quota.test.mjs for synthetic
quota classification without exhausting any live quota.

The expanded authenticated probe requesting shell, web and file access
was rejected by automatic approval review because experimenting with those
capabilities in a container containing the login volume could expose
credentials. It was not run. Complete runtime isolation remains unverified.

The --offline-tools mode uses a localhost-only HTTP fixture in Docker with
--network none, no mounts, and a fresh Codex home. The fixture deliberately
rejects the request after recording it; no real model runs. The checker
asserts an empty tool registry, no Authorization header, the presence of
the admitted text, and absence of randomly generated canaries in synthetic
outside-context, Fixed, patch, regression-test and prior-run files. This
verifies the request built for the local fixture provider. It does not
establish the authenticated ChatGPT provider's exact tool registry.

An authenticated config/read assertion now verifies the effective web
search policy and all eight disabled feature flags. The same assertion
passed in the credential-free fixture. Only assertion results are printed.
This evidence supplements the earlier live shell-only probe and the
offline empty registry. It does not exercise broad file or network access
during an authenticated model turn.

The opt-in --offline-tools --strict-profile fixture selects the documented
named permission profile admission-read-input. It grants read access to the
temporary input directory, explicitly denies /auth, and disables command
network access. The test runs with no login volume and no external network.
On the current Docker Desktop environment, App Server loaded the profile
but refused to start the first thread: bubblewrap could not create a user
namespace. The ordinary offline and quota tests still pass. The strict
profile is not admitted on this environment.

Ubuntu WSL2 passed the strict offline fixture twice using the exact Linux
Node and Codex binaries copied from compare-v01-admission. Stage those
binaries as node and codex alongside check.mjs, then pass that directory's
Linux path to run-strict-linux.sh. The wrapper stages only those files and
runs in a separate bubblewrap network namespace with a cleared environment,
a temporary home, and no Windows home or Docker auth volume mounted. The
named profile was active on both empty threads and the localhost capture
contained no credentials, tool declarations or protected fixture payloads.
This is a WSL offline result; Docker Desktop host namespace failure and
the full authenticated Docker isolation acceptance remain open.

## WSL2 admission gateway

This admission harness is separate from the application integration. The
real Provider integration will use a reviewed Worker client and final
test-artifact schema after a positive #2 decision.

On a clean Windows x64 development computer, install Docker Desktop in
Linux-container mode and Ubuntu WSL2. Check the actual kernel, CPython,
Bubblewrap and OpenSSL with:

```powershell
wsl.exe -d Ubuntu -- uname -r
wsl.exe -d Ubuntu -- bwrap --version
wsl.exe -d Ubuntu -- python3 --version
wsl.exe -d Ubuntu -- openssl version
```

The local admission candidate uses Codex 0.172.0 and Node from the pinned
image, Ubuntu WSL kernel 6.18.58.1 and Bubblewrap 0.11.1. The rest of the
application continues to use its original Compose services. From the
repository root in PowerShell:

```powershell
./checks/codex/stage-wsl-admission.ps1
$repo = (wsl.exe -d Ubuntu -- wslpath -u ($PWD.Path.Replace('\', '/'))).Trim()
wsl.exe -d Ubuntu -- sh "$repo/checks/codex/run-strict-linux.sh" "$repo/.scratch/strict-wsl"
wsl.exe -d Ubuntu -- sh "$repo/checks/codex/run-strict-wsl-auth.sh" login "$repo/.scratch/strict-wsl"
```

Complete the official ChatGPT device login in that terminal. Do not paste
the device code into chat or logs. Keep the WSL authorization directory
private and do not copy the Docker authorization volume into WSL.
Reuse the WSL login on later launches. Start Web, Runner and the protected
Gateway with the production Worker route:

```powershell
./checks/codex/start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex
```

```powershell
./checks/codex/probe-wsl-gateway.ps1 -Distribution Ubuntu -ReadinessOnly
```

The gateway listens on WSL loopback port 18444. The Worker probe uses the
public certificate as its only trust root and transfers the bearer token
through stdin without printing it. The certificate, private key and token
are created under the WSL user's private state directory. They are not in
the repository or in the model sandbox. The readiness probe performs TLS,
authentication and schema checks without starting a model turn. For an offline file policy test, use:

```powershell
wsl.exe -d Ubuntu -- sh "$repo/checks/codex/probe-strict-filesystem.sh" "$repo/.scratch/strict-wsl"
```

An HTTP 401 means the gateway token is absent or invalid. AUTH_REQUIRED
means official WSL login is needed; SERVICE_UNAVAILABLE means the runtime
or login checker could not start. Connection refused indicates the
gateway is stopped or WSL loopback forwarding is unavailable. Check
the listener and Docker host route before retrying. Certificate errors
must be resolved by updating trusted admission certificate material,
by renewing the Gateway certificate and updating the Worker trust root.
The startup command renews the seven-day certificate if it expires within
five minutes. For planned early renewal, add `-RenewCertificate` during an
idle window. The launcher waits for the old loopback listener to close,
retains the WSL authorization, key and bearer token, and recreates Web if
the mounted certificate needs replacing. Verify `/api/providers/codex`
returns `ready=true` before using Codex.

Codex startup does not start or wait for Ollama. Ollama can be started
separately with [its launcher](../ollama-container/README.md); it keeps the
running Web container and its Codex configuration.

The second-developer reproduction is an unchecked criterion in Issue #16.

## Local admission decision

Evidence from the actual Docker Worker and authorized WSL2 strict sessions
supports local admission of this configuration. Through the HTTPS gateway,
TLS pinning, bearer rejection, schema validation, allowed context,
incremental events, structured GPT-6.2 Sol result, explicit interruption
and bounded unavailable-endpoint handling passed. WSL and Windows
listeners were both bound to 127.0.0.1. The unauthenticated presence of the
service on another machine was not exercised.

On separate authorized strict turns, the model returned unavailable
for a harmless shell request and for four named synthetic protected files.
The gateway saw no tool item or protected marker. Effective config
disabled web search, apps, plugins and delegation, and the live MCP
catalog was empty. In a credential-free runtime probe, the strict
sandbox read allowed content, denied synthetic /auth and outside files,
and could not reach an otherwise reachable local TCP listener. The
offline request capture found no tool declarations or protected contents.
These are complementary tests, not a broad network probing exercise in
an authorized container.

First launch after official login:
`./checks/codex/start-wsl-admission.ps1`. The script starts the admission
gateway and Compose and runs only the readiness check; it does not
generate model output. The full probe remains an explicit command.
Portability remains an unchecked criterion in #16. No quota was
deliberately exhausted.

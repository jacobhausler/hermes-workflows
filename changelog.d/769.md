bump: patch

fix(wf): a bare `HTTP <code>` mention in captured output is evidence, never a transient sentinel (est-orcj9.281)

The line-scoped transient sentinels used to include the explicit
`HTTP 429` / `HTTP 502-504` codes, so ANY capture line quoting an HTTP
status — including verdict prose ("no HTTP 503") — committed
`failure kind=transient` at rc=0 with all writes landed; two measured
waves exhausted the retry budget and stopped on verified-good work.
The transport family is now the anchored `API call failed after N
retries` line the agent CLI prints (which carries the code anyway)
plus the overloaded / usage-limit / connection-reset phrases: HTTP
status codes count only inside that anchor, and a rc!=0 death quoting
only a bare status line lands deterministic, exactly as the CLI's own
exhausted-retry framing decides.

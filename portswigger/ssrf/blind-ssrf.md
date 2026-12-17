# Blind SSRF

Blind SSRF occurs when an application makes a server-side request but does not return the fetched response in the user-facing response. A normal page response therefore may not show whether the request happened.

## Detection

In a permitted lab, use a unique identifier and a callback destination that you control. Check whether an interaction arrives and correlate its time and identifier with the test. Record the exact input and evidence. A callback confirms an interaction from an observed network source; it does not by itself prove access to internal systems or establish which application component initiated it.

If no callback arrives, that is inconclusive: outbound traffic may be blocked, delayed, filtered, or routed through infrastructure that changes the source. Avoid treating timing differences alone as confirmation.

## Safe validation

Use only controlled callback infrastructure and authorized lab targets. Do not make callbacks to unrelated third parties, request sensitive internal resources, or collect more data than needed to establish the behavior.

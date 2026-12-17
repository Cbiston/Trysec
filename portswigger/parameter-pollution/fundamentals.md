# Fundamentals



## Core idea

Server-side parameter pollution can occur when an application puts user-controlled input into a request to an internal API without encoding it safely. Delimiters in that input may be interpreted as request syntax, allowing parameters to be injected or existing parameters to be overridden.

## Input surfaces to consider

- Query parameters
- Form fields
- HTTP headers
- URL path parameters

## Potential impact to investigate

- Override an existing parameter
- Change application behavior
- Access data the user is not authorized to access

## Evidence standard for an exercise

Trace the supplied value into the server-side request or observe a reliable downstream effect. Distinguish literal data from newly parsed parameters, compare behavior with a benign control, and establish the impact before calling the behavior a vulnerability. A changed response or accepted input alone is not sufficient.

## Questions for each lab

1. Which user-controlled field reaches a server-side request?
2. What encoding and parsing layers are involved?
3. Which delimiter or duplicate-key behavior is being tested?
4. Does the input alter an existing parameter or create a new one?
5. What concrete application or authorization impact follows?
6. What benign control and repeatable evidence support the conclusion?

## Source captured

PortSwigger Web Security Academy, “Server-side parameter pollution” overview page. The screenshot describes internal APIs, unsafe embedding of user input in server-side requests, parameter injection/override, and query, form, header, and path inputs.


## Terminology and scope

- The Academy notes that this issue is sometimes called HTTP parameter pollution. That term can also describe a WAF-bypass technique, so these notes use **server-side parameter pollution** for this topic.
- Server-side parameter pollution is distinct from server-side prototype pollution; the similar names do not imply similar mechanics.

## Distinguish SSPP from parameter parsing

Seeing a parameter in a browser request, adding a second value, or observing an extra field in a response does not by itself establish server-side parameter pollution. Those observations may show how the exposed endpoint parses repeated parameters or selects response fields.

For SSPP, build and support the two-step data-flow claim:

```text
user-controlled input in the incoming request
    -> unsafe construction/encoding of a downstream request
    -> internal API parses the input as a new or overridden parameter
    -> security-relevant effect
```

An endpoint or operation label can help identify the handler, but does not prove that a downstream request exists or that the value is forwarded into it. Seek evidence of the downstream parameter flow or a reliable, controlled effect that demonstrates it. Keep the following conclusions separate:

- **Parameter handling:** how the exposed endpoint interprets repeated keys, arrays, commas, delimiters, encoding, or nested fields.
- **SSPP:** an input changes the structure or meaning of a server-side request to an internal API because it was not safely encoded.
- **Impact:** the resulting override, behavior change, or access to data the principal is not authorized to access.

## Operation and parameter mapping

Use CRUD-like reasoning to inventory a resource's operations without treating parameters as CRUD resources. For each create, read, update, or delete/deactivate action, record:

- parameter name and location (query, form, JSON, path, header, or cookie);
- encoded and decoded form, including whether the parameter is repeated or nested;
- whether the value is user-controlled, UI-generated, or a fixed application value;
- baseline value, observed response, and authoritative state change, if any;
- whether there is evidence that the application forwards it into another request.

During a controlled comparison, vary one parameter behavior and keep the other inputs fixed. Record the cost of the test in persistent objects or state changes. For example, if repeating a response-field selector adds the requested field, classify that as an observed selector behavior until downstream forwarding and security impact are demonstrated. Do not infer SSPP from a parser difference alone.

For an encoded-separator probe, inspect the exact value the validator says it received. If the separator appears inside one rejected property name, that is evidence that this tested input was treated as a value at that validation point, rather than as a newly parsed parameter. Record it as a bounded negative result for that encoding and endpoint. It does not prove that every decoding layer, parameter location, or endpoint handles the input identically.

When comparing encoding depth, change only that encoding between requests. If both variants are rejected as the same composite property, record both bounded results and stop treating that selector as evidence of a second parameter being parsed on that path. Continue SSPP research only from a distinct, evidence-backed input-to-downstream-request path.

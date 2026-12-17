# Constructing a web cache poisoning attack

## Attack phases

The Academy describes three broad steps:

1. Identify and evaluate unkeyed inputs.
2. Elicit a harmful response from the back-end server.
3. Get that response cached.

These phases must all succeed. Finding an unkeyed input alone does not establish a cache poisoning vulnerability.

## 1. Identify and evaluate unkeyed inputs

An unkeyed input is a request component that the cache ignores when deciding whether a request matches a stored response, although the server may still process it. Headers are one possible source. The specific inputs supported by the server and excluded from the cache key vary by application and cache.

In an authorized test, add one harmless, unique input at a time and compare the response with the baseline. Look for direct reflection or a change in response behavior. Subtle differences can be investigated with a response comparison tool such as Burp Comparer. A response difference shows that the input may affect the origin response; it does not by itself prove that the input is unkeyed or that the response can be poisoned.

### Param Miner

The Academy describes Burp's Param Miner extension as a way to automate header guessing. From a request's context menu, choose **Guess headers**. Param Miner sends probes using candidate headers and reports inputs that appear to affect the response. In Burp Professional, findings may appear in the Issues pane; in Community Edition, check the extension's Output tab. Treat a reported unkeyed input as a lead to validate manually: it does not by itself prove that the response is cached or shared with other requests.

### Cache-busting during probes

On a live site, probing an unkeyed input can cause a generated response to be cached and served to other visitors. Make each probe use a unique cache key so the response is isolated to the tester. The Academy suggests adding a unique cache-buster parameter to the request line, or enabling Param Miner's option to add one automatically. First verify that the chosen cache-buster is included in the target's cache key; otherwise the probes may still collide with each other or with normal traffic. Keep testing within the authorized scope.

## 2. Elicit a harmful response from the back-end server

After identifying a candidate unkeyed input, determine exactly how the application processes it. An input reflected into a response without suitable sanitization, or used to generate other response data, may provide a way to influence the response. Check the context and encoding of any reflection; reflection alone does not establish exploitability. Use a harmless marker and validate any potentially harmful behavior only in a controlled lab or authorized test.

## 3. Get the response cached

Even if an input can influence the origin response, poisoning requires the cache to store that response and serve it to requests with the matching cache key. Cacheability can depend on factors including the route, file extension, content type, status code, and response headers. These rules vary by cache, so test the target's behavior rather than assuming a response is cacheable.

Compare controlled requests and inspect cache indicators and response headers. Establish that the manipulated response is stored, then make a clean request with the same cache key and check whether it receives that response. On live systems, ensure every probe uses a verified unique cache key to avoid affecting other visitors.

## Evidence to collect

- Baseline request and response.
- Modified request with exactly one candidate input changed.
- Whether and how the response changes.
- Cache key and cache behavior evidence, tested separately where possible.
- A clean request sharing the suspected key, to determine whether it receives the changed response.

Use harmless markers and stay within the authorized lab or assessment scope.

## Source

- [PortSwigger Web Security Academy: Web cache poisoning](https://portswigger.net/web-security/web-cache-poisoning) — “Constructing an attack” / “Identify and evaluate unkeyed inputs”.

# Stored XSS: overview

Stored XSS (also called **persistent** or **second-order XSS**) occurs when an application receives untrusted data, stores it, and later includes it unsafely in an HTTP response.

## Comment example

1. A user submits a blog comment in a request, such as `POST /post/comment`.
2. The application stores the comment.
3. Later, someone visits that blog post. The response includes the stored comment in the page.
4. If the application has treated the comment as executable markup instead of safely displaying it as text, the visitor's browser may execute it in the site's origin.

The important difference from reflected XSS is **when the input comes back**. Reflected input returns in the immediate response to the request that supplied it. Stored input returns in a later response, potentially to many visitors. The person affected may not be the person who submitted the content.

## URL encoding is not output encoding

Form submissions may represent characters such as `<` and `>` with URL-encoded forms like `%3C` and `%3E`. That is a way to transport the submitted value in an HTTP request; it does not automatically make the value safe when the application later renders it. The server may decode the form value, store it, and then include it in a later HTML response. Safety depends on encoding or sanitizing for the output context when rendering, not merely on how the request represented the bytes.

## Why it matters

Stored content can deliver the issue from within the application itself: a visitor sees the affected page as part of ordinary use. This can make delivery more reliable than reflected XSS, which typically needs a victim to visit a specially crafted URL.

## Core defense

Treat user-submitted content as data. Apply context-appropriate output encoding when rendering it, and use safe APIs that insert text rather than parsing it as HTML. Validate and sanitize rich HTML only when the feature truly needs to accept markup.

## Source

- [PortSwigger: Stored XSS](https://portswigger.net/web-security/cross-site-scripting/stored)

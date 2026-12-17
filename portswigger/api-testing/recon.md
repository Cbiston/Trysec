# API reconnaissance

Start by learning as much as possible about the API to map its attack surface.

## Identify endpoints

An endpoint is a location where an API receives a request concerning a resource. For example, `GET /api/books` might retrieve a book list, while `/api/books/mystery` might retrieve a filtered list. Record the method, path, resource, and observed response for each endpoint.

## Map how to interact

For each endpoint, determine:

- Input data, including required and optional parameters.
- Accepted request types, including HTTP methods and media/content formats.
- Rate limits and authentication mechanisms.

Use normal application traffic, available documentation, and controlled requests to build the map. Keep tests within authorized scope and preserve a baseline for comparisons.

## Identify endpoints from application behavior

Browse the application even when API documentation is available; specifications may be inaccurate or out of date. Burp Scanner can crawl the application, after which you can manually investigate interesting attack surface with Burp's browser.

Look for API-shaped URL paths such as `/api/` and inspect JavaScript files for endpoint references that normal browser navigation may not trigger. Burp Scanner extracts some endpoints during crawling. For broader JavaScript endpoint extraction, the Academy mentions the JS Link Finder BApp; manual JavaScript review in Burp is another option.

After identifying endpoints, exercise them with Burp Repeater and compare responses with normal application traffic. Keep an endpoint inventory with method, path, input schema, authentication context, response, and source of discovery.

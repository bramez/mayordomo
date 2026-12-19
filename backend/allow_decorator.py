from functools import wraps

from flask import make_response, request


def crossdomain(origin="*", methods=None, headers=None, max_age=21600):
    methods = methods or ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    headers = headers or ["Origin", "X-Requested-With", "Content-Type", "Accept"]
    allowed_methods = ", ".join(methods)
    allowed_headers = ", ".join(headers)

    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if request.method == "OPTIONS":
                response = make_response("", 200)
            else:
                response = make_response(f(*args, **kwargs))

            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = allowed_methods
            response.headers["Access-Control-Allow-Headers"] = allowed_headers
            response.headers["Access-Control-Max-Age"] = str(max_age)
            return response

        return wrapper

    return decorator

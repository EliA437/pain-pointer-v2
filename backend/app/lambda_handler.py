"""AWS Lambda entry point: Mangum translates API Gateway events into ASGI requests.

The database connection string is a secret, so it is not kept in a plain environment
variable. Instead MONGODB_URI_PARAM names an encrypted SSM Parameter Store parameter that is
read once per cold start, before the app (and its settings) are created.
"""

import os


def _load_secrets() -> None:
    param = os.environ.get("MONGODB_URI_PARAM")
    if param and not os.environ.get("MONGODB_URI"):
        import boto3

        ssm = boto3.client("ssm")
        os.environ["MONGODB_URI"] = ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"][
            "Value"
        ]


_load_secrets()

from mangum import Mangum  # noqa: E402

from app.main import app  # noqa: E402

handler = Mangum(app, lifespan="auto")

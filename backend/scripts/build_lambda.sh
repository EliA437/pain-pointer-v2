#!/usr/bin/env bash
# Builds dist/lambda.zip for AWS Lambda (Python 3.14, arm64) from the locked dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf dist/lambda-build dist/lambda.zip
mkdir -p dist/lambda-build

# Exact locked versions, production dependencies only.
uv export --frozen --no-dev --no-hashes --no-emit-project -o dist/requirements.txt >/dev/null

# Linux/arm64 builds of every package, even though this may run on a Mac.
uv pip install --quiet --target dist/lambda-build \
  --python-platform aarch64-manylinux2014 --python-version 3.14 --only-binary :all: \
  -r dist/requirements.txt

# Lambda's Python runtime already ships boto3/botocore, so leave them out to keep the zip small.
rm -rf dist/lambda-build/boto3* dist/lambda-build/botocore* dist/lambda-build/s3transfer* \
       dist/lambda-build/awscrt* dist/lambda-build/**/__pycache__ 2>/dev/null || true
find dist/lambda-build -name "__pycache__" -type d -prune -exec rm -rf {} +

cp -R app dist/lambda-build/app
find dist/lambda-build/app -name "__pycache__" -type d -prune -exec rm -rf {} +

(cd dist/lambda-build && zip -q -r ../lambda.zip .)
echo "Built dist/lambda.zip: $(du -h dist/lambda.zip | cut -f1) zipped, $(du -sh dist/lambda-build | cut -f1) unzipped"

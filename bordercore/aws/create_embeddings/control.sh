#!/bin/bash
set -euo pipefail

# Resolve shared sources and Docker context relative to this script.
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

# Disable the AWS CLI v2 pager so `aws` never blocks on `less` under a TTY
# (e.g. when run via `script -qc`); otherwise control.sh can hang after the call.
export AWS_PAGER=""

IMAGE_REPO=192218769908.dkr.ecr.us-east-1.amazonaws.com/create-embeddings-lambda
FUNCTION=CreateEmbeddings
LAMBDA=create-embeddings-lambda
REGION=us-east-1
TAG=${TAG:-latest}

# Among other things, this caches the "RUN pip install -r requirements.txt" step
export DOCKER_BUILDKIT=1


build() {

    cp ../../lib/embeddings.py ./lib/

    docker build -t "$LAMBDA:$TAG" .

    docker tag "$LAMBDA:$TAG" "$IMAGE_REPO:$TAG"

    docker push "$IMAGE_REPO:$TAG"

    exit 0
}

run() {

    docker run -p 9000:8080 --rm -e "DRF_TOKEN=$DRF_TOKEN" -e "ELASTICSEARCH_ENDPOINT=${ELASTICSEARCH_ENDPOINT}" -e "OPENAI_API_KEY=$OPENAI_API_KEY" "$LAMBDA:$TAG"

    exit 0

}

update() {
    local digest image_uri revision_id deployed state status resolved_image

    # Resolve the tag once so a concurrent push cannot change this deployment.
    digest=$(aws ecr describe-images --region "$REGION" \
        --repository-name "${IMAGE_REPO##*/}" --image-ids "imageTag=$TAG" \
        --query 'imageDetails[0].imageDigest' --output text)
    if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
        echo "Invalid ECR image digest; refusing to update $FUNCTION." >&2
        exit 1
    fi
    image_uri="$IMAGE_REPO@$digest"
    revision_id=$(aws lambda get-function --region "$REGION" \
        --function-name "$FUNCTION" --query 'Configuration.RevisionId' --output text)
    if [[ -z "$revision_id" || "$revision_id" == None ]]; then
        echo "Missing Lambda revision; refusing to update $FUNCTION." >&2
        exit 1
    fi
    aws lambda update-function-code --region "$REGION" \
        --function-name "$FUNCTION" --image-uri "$image_uri" \
        --revision-id "$revision_id" \
        --query '{State:State,LastUpdateStatus:LastUpdateStatus,RevisionId:RevisionId}'
    aws lambda wait function-updated-v2 --region "$REGION" --function-name "$FUNCTION"
    deployed=$(aws lambda get-function --region "$REGION" \
        --function-name "$FUNCTION" \
        --query '[Configuration.State,Configuration.LastUpdateStatus,Code.ResolvedImageUri]' \
        --output text)
    read -r state status resolved_image <<< "$deployed"
    if [[ "$state" != Active || "$status" != Successful || "$resolved_image" != "$image_uri" ]]; then
        echo "Lambda verification failed for $FUNCTION: $deployed" >&2
        exit 1
    fi
    printf 'Verified %s: %s\n' "$FUNCTION" "$resolved_image"
    exit 0
}

usage() {
    echo "Usage: $0 [-b] [-r] [-u]"
    echo "  -b: build and push image"
    echo "  -r: run lambda docker image"
    echo "  -u: update lambda and verify the active image"
    echo "  TAG may select a release tag (default: latest)."
    exit 1
}

# Build/push and activation are deliberately separate invocations.
[[ $# -eq 1 ]] || usage
case "$1" in
    -b) build ;;
    -r) run ;;
    -u) update ;;
    *) usage ;;
esac

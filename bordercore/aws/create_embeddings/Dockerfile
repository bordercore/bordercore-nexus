FROM public.ecr.aws/lambda/python:3.10

# Copy requirements.txt
COPY requirements.txt ${LAMBDA_TASK_ROOT}

# Install the specified packages
RUN pip install -r requirements.txt

# Package the encoding data so fresh Lambda environments can tokenize without
# downloading it from an IPv4-only host. Keep the cache readable at runtime.
ENV TIKTOKEN_CACHE_DIR=${LAMBDA_TASK_ROOT}/tokenizer-cache
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
RUN chmod -R a+rX "${TIKTOKEN_CACHE_DIR}"

# Copy function code
RUN mkdir ${LAMBDA_TASK_ROOT}/lib
COPY lib/embeddings.py ${LAMBDA_TASK_ROOT}/lib/
COPY create_embeddings_lambda.py ${LAMBDA_TASK_ROOT}

# Set the CMD to your handler
CMD [ "create_embeddings_lambda.handler" ]

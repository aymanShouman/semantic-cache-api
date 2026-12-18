# Semantic Caching LLM API (CS489 Cloud Computing — Phase 2)

Production FastAPI service with persistent semantic caching (**PostgreSQL + pgvector**), lightweight **ONNX Runtime** embeddings (`all-MiniLM-L6-v2`, 384-dim, no PyTorch), **Groq Cloud LLM** integration, API key authentication, persistent rate limiting, safety guards against false cache hits, and full **AWS** deployment via CloudFormation.

> Original research artifacts (`CloudProject/Untitled76.ipynb` and `CloudProject/Dataset/questions.csv`) are preserved untouched in their separate folder.

## Live AWS Deployment
- **HTTPS Interactive UI (CloudFront + ALB):** https://d2i5hsg3wa32dn.cloudfront.net/ui
- **Readiness Endpoint:** https://d2i5hsg3wa32dn.cloudfront.net/ready
- **AWS Region:** `eu-north-1` (Stockholm)

## Reproducibility: AWS Setup & Commands (A4)

### 1. Deploy the Full AWS Stack via CloudFormation (B1–B7, C1–C3)
```bash
aws cloudformation deploy \
  --stack-name semantic-cache-stack \
  --template-file infrastructure/cloudformation.yaml \
  --region eu-north-1 \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    ProjectName=semantic-cache-api \
    InstanceType=t3.micro \
    DatabaseUrl="<POSTGRES_PGVECTOR_URL>" \
    GroqApiKey="<GROQ_API_KEY>" \
    AdminApiKey="<ADMIN_API_KEY>" \
    ApiKeyPepper="<API_KEY_PEPPER>"
```

### 2. Upload Dataset to S3 & Run Real ONNX Evaluation on EC2 (B2, B3)
```bash
BUCKET=$(aws cloudformation describe-stacks --stack-name semantic-cache-stack --region eu-north-1 --query "Stacks[0].Outputs[?OutputKey=='S3BucketName'].OutputValue" --output text)
aws s3 cp ../CloudProject/Dataset/questions.csv s3://$BUCKET/raw/questions.csv --region eu-north-1

# Execute directly inside the EC2 Docker container using its IAM Instance Profile:
python evaluation/run_aws_s3_eval.py --bucket $BUCKET --max-rows 2000 --sample-size 400 --seed 42
```

### 3. Invoke Serverless Results Summarizer Lambda (C2)
```bash
aws lambda invoke --function-name semantic-cache-api-results-summarizer --region eu-north-1 out.json && cat out.json
```

### 4. Run Local Automated Tests (38 Tests)
```bash
python -m pytest -v
```

### 5. Local Docker Compose (Development)
```bash
cp .env.example .env
docker compose up --build
docker compose exec api python -m app.cli create-key --name demo-user
```

## Documentation & Evidence
- [AWS Architecture & Diagram](docs/AWS_ARCHITECTURE.md)
- [CS489 Presentation Deck](docs/CS489_PRESENTATION.md)
- [Comparison Charts](docs/charts/)
- [Security Audit](docs/SECURITY_AUDIT.md)
- [Original Artifact Preservation Report](docs/PRESERVATION_REPORT.md)

# AWS Architecture (CS489 Phase 2 — `infrastructure/cloudformation.yaml`)

## Exact Deployed Architecture Diagram

```mermaid
flowchart TB
    User["Internet Client / Browser"] -->|HTTP :80| IGW["Internet Gateway"]
    IGW --> ALB["Application Load Balancer (2 AZs: Public Subnet A & B)"]
    ALB -->|HTTP :8000| ASG["Auto Scaling Group (Min 1 / Max 2, CPU 60%)"]

    subgraph VPC["VPC (10.0.0.0/16) — 2 Availability Zones"]
        subgraph PubA["Public Subnet A (10.0.1.0/24)"]
            EC2A["EC2 t3.micro (Ubuntu 24.04 + Docker + ONNX + 16GB gp3 EBS)"]
        end
        subgraph PubB["Public Subnet B (10.0.2.0/24)"]
            EC2B["EC2 Scale-Out Instance (ASG)"]
        end
        subgraph Priv["Private Subnets A & B (10.0.11.0/24, 10.0.12.0/24)"]
            Reserved["Isolated Private Tier"]
        end
    end

    ASG --> EC2A
    ASG --> EC2B
    EC2A -->|IAM Instance Profile (No Keys)| S3["Amazon S3 (raw/ processed/ results/, Block Public Access ON, Versioning ON)"]
    EC2A -->|awslogs driver| CW["CloudWatch Logs, Dashboard & 5XX Alarm"]
    S3 --> Lambda["AWS Lambda (results-summarizer) + IAM Role"]
    Lambda --> CW
    ECR["Amazon ECR (Docker Registry, ScanOnPush)"] -.->|Container Image| EC2A
    EC2A -->|TLS + SSL| DB["PostgreSQL + pgvector"]
    EC2A -->|HTTPS| Groq["Groq Cloud LLM API"]
```

## Rubric Coverage Summary
- **B1:** Diagram matches `infrastructure/cloudformation.yaml` 1:1.
- **B2 (Gate):** EC2 `t3.micro`, Ubuntu 24.04 AMI via SSM parameter, 16 GiB encrypted `gp3` EBS, `UserData` runs Docker container.
- **B3:** S3 bucket with `raw/`, `processed/`, `results/`, Block Public Access ON, Versioning Enabled, SSE-S3 AES256, `evaluation/run_aws_s3_eval.py` reads/writes via `boto3`.
- **B4:** Least-privilege IAM Role + Instance Profile (no AWS keys in code/repo).
- **B5:** 2-AZ VPC with Public + Private Subnets, IGW, ALB SG + EC2 SG (port 8000 only from ALB; no SSH from `0.0.0.0/0`).
- **B6:** ALB + Launch Template + Auto Scaling Group across 2 AZs with CPU target-tracking scaling.
- **B7:** CloudWatch Log Group (`/aws/ec2/semantic-cache-api`), Dashboard, and `HTTPCode_Target_5XX_Count` Alarm.
- **C1/C2/C3 Bonus:** Amazon ECR repository (`C1`), AWS Lambda summarizer (`C2`), CloudFormation stack (`C3`).

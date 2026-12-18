# CS489 Cloud Computing — Phase 2 Presentation Deck
**Project:** Semantic Caching LLM API on AWS  
**Live HTTPS Demo:** https://d2i5hsg3wa32dn.cloudfront.net/ui  
**GitHub:** https://github.com/aymanShouman/semantic-cache-api  

---

## Slide 1 — Title & Team (Speaker: Member 1)
- **Title:** Semantic Caching LLM API: Reducing Cloud LLM Latency & Cost on AWS
- **Course:** CS489 Cloud Computing — Phase 2
- **Problem Statement (A1):** Calling Cloud LLMs for every user query incurs high latency (`~3.9s`) and repeated token costs, even when users ask semantically equivalent questions.
- **Proposed Solution:** Persistent semantic caching layer using `all-MiniLM-L6-v2` (quantized ONNX, 384-dim) + PostgreSQL `pgvector` (HNSW) + semantic safety guards, deployed on AWS.

---

## Slide 2 — Baseline & Literature Motivation (Speaker: Member 1)
- **Limitations of Exact-Match Caching:** Minor rephrasing (`"Explain cloud auto scaling"` vs `"Describe how cloud auto scaling works"`) causes 0% cache hits.
- **Limitations of Naive Cosine Caching (Our Baseline):** Relying on cosine similarity alone (`0.80`) reuses answers across negations (`"NOT"`), different numbers/dates, currencies, or locations (33.33% false cache hit rate).
- **Our Improvement:** Hybrid Exact SHA-256 + `pgvector` HNSW cosine similarity + deterministic **Safety Guards** (negation, numbers, currency, entities, intent, time-sensitive bypass).

---

## Slide 3 — AWS Cloud Architecture (B1) (Speaker: Member 2)
- **Show Diagram:** `docs/AWS_ARCHITECTURE.md` (Mermaid diagram)
- **Region:** `eu-north-1` (Stockholm), **2 Availability Zones** (`eu-north-1a`, `eu-north-1b`)
- **Edge & HTTPS:** Amazon CloudFront (`d2i5hsg3wa32dn.cloudfront.net`) → Application Load Balancer (`semantic-cache-api-alb`)
- **VPC (`10.0.0.0/16`):** 2 Public Subnets + 2 Private Subnets + Internet Gateway
- **Compute:** Auto Scaling Group (`Min=1, Max=2`) + Launch Template (`t3.micro`, Ubuntu 24.04, 16 GiB encrypted gp3 EBS, Docker)
- **Storage & DB:** Amazon S3 (`raw/`, `processed/`, `results/`) + PostgreSQL `pgvector 0.8.7`
- **Bonus Services:** Amazon ECR (`C1`), AWS Lambda (`C2`), CloudFormation (`C3`)

---

## Slide 4 — Compute, Storage & IAM Security (B2, B3, B4, B5) (Speaker: Member 2)
- **EC2 Compute (B2):** `t3.micro` runs FastAPI + ONNX Runtime (`~138 MiB` RAM, `< 27%` of 512 MiB) + S3 benchmark evaluation.
- **S3 Layout (B3):** `raw/questions.csv` (`60.7 MB`) → `processed/split_metadata.json` → `results/aws_onnx_benchmark_report.json` + PNG charts. **Block Public Access ON**, **Versioning Enabled**, **AES256 Encryption**.
- **IAM & Network Security (B4, B5):**
  - Zero AWS access keys in code/GitHub — EC2 uses `EC2AppRole` Instance Profile.
  - No SSH from `0.0.0.0/0` — managed via AWS SSM Session Manager.
  - EC2 port `8000` accepts traffic **only** from `ALBSecurityGroup`.
  - API protected by peppered HMAC-SHA256 `X-API-Key`, `X-Admin-Key`, and PostgreSQL atomic `usage_buckets` rate limiting.

---

## Slide 5 — Scalability, Monitoring & IaC Bonus (B6, B7, C1–C3) (Speaker: Member 3)
- **Scalability (B6):** Application Load Balancer distributing across 2 AZs + Auto Scaling Group (`TargetTrackingScaling` at 60% CPU).
- **Monitoring (B7):** CloudWatch Log Group (`/aws/ec2/semantic-cache-api`), Dashboard (`semantic-cache-api-dashboard`), and `HTTPCode_Target_5XX_Count` Alarm.
- **C1 Bonus (ECR):** Docker image (`158.5 MB`) pushed to `023266517175.dkr.ecr.eu-north-1.amazonaws.com/semantic-cache-api:latest`.
- **C2 Bonus (Lambda):** `semantic-cache-api-results-summarizer` summarizes S3 `results/` to CloudWatch (`StatusCode: 200`).
- **C3 Bonus (CloudFormation):** Entire stack defined in `infrastructure/cloudformation.yaml`.

---

## Slide 6 — Experimental Results vs Baselines (A3) (Speaker: Member 4)
- **Include Charts:**
  - `docs/charts/cache_accuracy_comparison.png`
  - `docs/charts/latency_speedup_comparison.png`
- **Offline ONNX Benchmark on EC2 (Quora Question Pairs, 240 untouched test pairs, connected-component split):**
  - `No Cache` / `Exact Match`: `0%` hit rate
  - `Cosine Only (0.80)`: `40.0%` hit rate | `33.33%` false hit rate (`32` FP) | `Precision = 0.6667` | `F1 = 0.6667`
  - `Improved (+Safety Guards)`: `31.25%` hit rate | **`32.0%` false hit rate (`24` FP — 25% fewer false hits)** | **`Precision = 0.6800`** | `9.23 ms` embedding/query
- **Live AWS ALB End-to-End Latency:**
  - Cloud LLM (Groq Avg): **`3,873.73 ms`**
  - Semantic Cache (`sim=0.9482`): **`192.01 ms`** (**~20x faster**)
  - Exact Cache (`sim=1.0`): **`138.83 ms`** (**~28x faster**)

---

## Slide 7 — Live Demo Script (All 4 Members)
1. Open **https://d2i5hsg3wa32dn.cloudfront.net/ui** (show `Ready · groq (qwen/qwen3.8-27b)`).
2. Send query: `"Explain cloud auto scaling in one sentence."` → `cloud_llm`.
3. Resend exact query → `exact_cache` (`~138 ms`, `sim 1.0`, tokens saved).
4. Send paraphrase: `"Describe how cloud auto scaling works in a single sentence."` → `semantic_cache` (`~192 ms`, `sim 0.9482`).
5. Send negation: `"How can I NOT use cloud auto scaling?"` → `safety_bypass` (`negation_mismatch`).
6. Show AWS Console: **CloudFormation Stack**, **EC2 + ASG**, **S3 (`raw/processed/results`)**, **CloudWatch Dashboard**, **ECR**, and **Lambda**.

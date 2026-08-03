# The Lazy Rebalancer

**The cheapest way back to your target portfolio.** Everyone says "rebalance." The math
(Gârleanu & Pedersen, 2013) says: when big trades cost disproportionately more, the optimal move is
to close only a *fraction* θ\* of the gap each month. This app finds your θ\* and shows the dollars
it saves — with an honest degenerate case: at low friction it plainly answers "just rebalance now."

- **Live app:** http://lazyrebalancer-web-677424233.s3-website-us-east-1.amazonaws.com
- **Demo video (with narration):** https://drive.google.com/file/d/16plDUp5B0ISHZc3MJzuvkaSc42Qx1BgG/view?usp=sharing

Educational calculator on your own targets and assumptions — not investment advice.

## AWS Architecture

```mermaid
flowchart TD
    U["User's browser"] -->|GET index.html| S3["Amazon S3<br/>static website hosting<br/>(single HTML file)"]
    U -->|"POST {action: search | quote | analyze}"| APIGW["Amazon API Gateway<br/>HTTP API + CORS"]
    APIGW -->|proxy integration| L["AWS Lambda<br/>Python 3.12, stdlib only"]
    L -->|"action: search"| Y1["Yahoo Finance<br/>ticker search"]
    L -->|"action: quote"| Y2["Yahoo Finance<br/>live prices"]
    L -->|"action: analyze"| OPT["θ* optimizer<br/>(grid search over 100 speeds)"]
    OPT --> BR["Amazon Bedrock<br/>Nova Lite — plain-English summary"]
    L -.->|execution role| IAM["AWS IAM<br/>Lambda role + Bedrock invoke policy"]
```

| Service | Role |
|---|---|
| **Amazon S3** | Hosts the single-file frontend as a static website |
| **Amazon API Gateway (HTTP API)** | Public front door; one proxy route to Lambda with CORS |
| **AWS Lambda** | One Python 3.12 function, three actions (`search`, `quote`, `analyze`), zero dependencies |
| **Amazon Bedrock (Nova Lite)** | Turns the numeric plan into three friendly sentences |
| **AWS IAM** | Execution role scoped to logs + Bedrock invoke |

Everything fits in the AWS Free Tier.

## Layout
- `lambda/lambda_function.py` — pure-Python θ\* optimizer + Amazon Bedrock (Nova Lite) plain-English
  summary. Zero dependencies. Local test: `python3 lambda/lambda_function.py`.
- `web/index.html` — single-file frontend; contains the identical math in JS as an offline fallback
  (works before any backend is configured).
- `local_server.py` — run the full app locally: serves `web/` and routes `POST /api` through the
  byte-identical Lambda handler. `python3 local_server.py` → http://localhost:8080
- `deploy.sh` — AWS CLI deployment: IAM role → Lambda → S3 static site (expose the function via an
  API Gateway HTTP API and paste that URL into `web/index.html` as `API_URL`).
- `article.md` — the AWS Builder Center challenge article.

## Deploy (AWS Free Tier)
```bash
aws configure          # once
bash deploy.sh         # creates role, Lambda, S3 site
# create an HTTP API in API Gateway with a proxy route to the Lambda,
# then paste the API endpoint into web/index.html as API_URL and re-upload to S3
```

## The math in one line
Total cost(θ) = Σ_months [ bps·traded + impact·(traded/portfolio)²·portfolio + drag·remaining-drift ],
minimized over θ ∈ (0, 1]. Quadratic impact is what makes laziness optimal; set it to 0 and θ\*=1.

# AWS Custom Autoscaling Face Recognition

A multi-tier elastic face recognition system on AWS with a custom autoscaling algorithm, built using EC2, SQS, S3, and Flask.

## Overview

This project implements a distributed face recognition pipeline on AWS that automatically scales compute resources based on demand. Instead of relying on AWS Auto Scaling Groups, the system implements a custom autoscaling algorithm that monitors SQS queue depth and dynamically launches or terminates EC2 instances accordingly.

The system processes concurrent image recognition requests end-to-end — from HTTP upload to face classification result — with a response time under 2 minutes for 50 concurrent requests.

## Architecture

```
Users → Web Tier (EC2) → SQS Request Queue → App Tier (EC2 x 0-20)
                ↑                                      ↓
                └────── SQS Response Queue ────────────┘
                                                       ↓
                                                  S3 (Input + Output Buckets)
```

### Components

**Web Tier**
- Single EC2 instance running a Flask API
- Accepts image uploads via HTTP POST
- Uploads images to S3 input bucket
- Sends messages to SQS request queue
- Polls SQS response queue for classification results
- Runs the custom autoscaling controller in a background thread

**App Tier**
- EC2 instances launched dynamically based on queue depth
- Each instance polls the SQS request queue for jobs
- Downloads images from S3, runs face recognition model
- Sends results back via SQS response queue and stores in S3 output bucket

**Custom Autoscaling Algorithm**
- Monitors SQS request queue depth every 2 seconds
- Scales out: launches new EC2 instance when queue depth exceeds running instance count (max 20)
- Scales in: terminates instances when queue is empty
- Maintains sequential instance naming for traceability

**Data Tier**
- S3 Input Bucket: stores uploaded images
- S3 Output Bucket: stores classification results

## Tech Stack

- **Language:** Python
- **Web Framework:** Flask
- **Cloud:** AWS EC2, SQS, S3
- **ML Model:** Face recognition via deep learning (ResNet-based)
- **Async Processing:** Python asyncio + ThreadPoolExecutor

## Project Structure

```
├── web_tier.py       # Flask web server + custom autoscaling controller
├── app_tier.py       # App tier worker — face recognition pipeline
├── requirements.txt  # Python dependencies
└── README.md
```

## Setup & Configuration

### Prerequisites

- AWS account with appropriate IAM permissions (EC2, SQS, S3)
- Python 3.8+
- AWS CLI configured with credentials

### AWS Resources Required

Before running, create the following AWS resources:

1. **Two SQS Queues:**
   - Request queue: `your-req-queue`
   - Response queue: `your-resp-queue`

2. **Two S3 Buckets:**
   - Input bucket: `your-input-bucket`
   - Output bucket: `your-output-bucket`

3. **EC2 AMI** for the App Tier with:
   - Face recognition model and weights installed
   - Python dependencies installed
   - App tier script configured to run on startup

4. **IAM Role** with EC2, SQS, and S3 access attached to App Tier instances

5. **Security Group** with appropriate inbound/outbound rules

### Configuration

Update the following constants in `web_tier.py` and `app_tier.py` before running:

```python
REQUEST_QUEUE_URL  = 'https://sqs.us-east-1.amazonaws.com/YOUR_ACCOUNT_ID/your-req-queue'
RESPONSE_QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/YOUR_ACCOUNT_ID/your-resp-queue'
INPUT_BUCKET       = 'your-input-bucket'
OUTPUT_BUCKET      = 'your-output-bucket'
AMI_ID             = 'your-ami-id'
IAM_ROLE           = 'your-iam-role-name'
SECURITY_GROUP_ID  = 'your-security-group-id'
```

### Installation

```bash
pip install -r requirements.txt
```

### Running the Web Tier

```bash
python web_tier.py
```

The server starts on `http://0.0.0.0:8080`. The autoscaling controller starts automatically in a background thread.

### Running the App Tier

The app tier is designed to run on EC2 instances launched by the autoscaler. To run manually for testing:

```bash
python app_tier.py
```

## API

### POST /

Upload an image for face recognition.

**Request:**
```
Content-Type: multipart/form-data
inputFile: <image.jpg>
```

**Response:**
```
filename:PersonName
```

**Example:**
```bash
curl -X POST http://your-web-tier-ip:8080/ \
  -F "inputFile=@test_image.jpg"
# Response: test_image:John
```

## Autoscaling Logic

The custom autoscaling algorithm runs every 2 seconds:

```
queue_length = number of messages in SQS request queue
running_instances = number of running app-tier EC2 instances

if queue_length > running_instances AND running_instances < 20:
    launch new EC2 instance

elif queue_length == 0 AND running_instances > 0:
    terminate one EC2 instance
```

This ensures zero idle instances when there is no load, and up to 20 parallel instances under peak load.

## Performance

| Workload | Target Completion Time |
|----------|----------------------|
| 10 concurrent requests | < 2 minutes |
| 50 concurrent requests | < 3 minutes |

## License

MIT

import boto3
import json
import subprocess
import os

# Initialize AWS clients
sqs = boto3.client('sqs', region_name='us-east-1')
s3 = boto3.client('s3', region_name='us-east-1')

# Define SQS queue URLs and S3 bucket names
REQUEST_QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/970547348298/1233164870-req-queue'
RESPONSE_QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/970547348298/1233164870-resp-queue'
INPUT_BUCKET = '1233164870-in-bucket'
OUTPUT_BUCKET = '1233164870-out-bucket'

def process_message(message):
    body = json.loads(message['Body'])
    filename = body['filename']
    s3_key = body['s3_key']

    # Download image from S3
    local_filename = f"/tmp/{filename}"
    s3.download_file(INPUT_BUCKET, s3_key, local_filename)

    # Process image using the face recognition model
    result = subprocess.check_output(['python3', 'face_recognition.py', local_filename]).decode('utf-8').strip()

    # Upload result to S3
    s3.put_object(Bucket=OUTPUT_BUCKET, Key=filename, Body=result)

    # Send response message to the response queue
    response_body = json.dumps({
        'filename': filename,
        'classification_result': result
    })
    sqs.send_message(QueueUrl=RESPONSE_QUEUE_URL, MessageBody=response_body)

    # Delete the processed message from the request queue
    sqs.delete_message(QueueUrl=REQUEST_QUEUE_URL, ReceiptHandle=message['ReceiptHandle'])

    # Clean up local file
    os.remove(local_filename)

while True:
    response = sqs.receive_message(QueueUrl=REQUEST_QUEUE_URL, MaxNumberOfMessages=1, WaitTimeSeconds=20)
    if 'Messages' in response:
        for message in response['Messages']:
            process_message(message)
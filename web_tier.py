from flask import Flask, request
import boto3
import json
import os
import threading
import time
import asyncio
from concurrent.futures import ThreadPoolExecutor

# Initialize AWS clients
ec2 = boto3.client('ec2', region_name='us-east-1')
sqs = boto3.client('sqs', region_name='us-east-1')
s3 = boto3.client('s3', region_name='us-east-1')

# Define SQS queue URLs and S3 bucket names
REQUEST_QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/YOUR_ACCOUNT_ID/your-req-queue'
RESPONSE_QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/YOUR_ACCOUNT_ID/your-resp-queue'
INPUT_BUCKET = 'your-in-bucket'
OUTPUT_BUCKET = 'your-out-bucket'
AMI_ID = 'your-ami-id'  # Replace with your AMI ID

# Define the IAM role and security group
IAM_ROLE = 'EC2-S3-SQS-Access'  # IAM role for App Tier
SECURITY_GROUP_ID = 'your-security-group-id'  # Replace with your security group ID

app = Flask(__name__)
executor = ThreadPoolExecutor()

# Async function to upload to S3 and send message to SQS
@app.route('/', methods=['POST'])
async def classify_image():
    file = request.files['inputFile']
    filename = os.path.splitext(file.filename)[0]
    
    # Upload to S3 asynchronously
    s3_key = f"{file.filename}"
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(executor, lambda: s3.put_object(Bucket=INPUT_BUCKET, Key=s3_key, Body=file))

    # Send message to SQS asynchronously
    message_body = json.dumps({'filename': file.filename, 's3_key': s3_key})
    await loop.run_in_executor(executor, lambda: sqs.send_message(QueueUrl=REQUEST_QUEUE_URL, MessageBody=message_body))

    # Poll the response queue asynchronously for the result
    response = await asyncio.gather(poll_response_queue(file.filename))
    return f"{filename}:{response[0]}"

# Poll the SQS response queue for classification result
async def poll_response_queue(filename):
    while True:
        response = sqs.receive_message(QueueUrl=RESPONSE_QUEUE_URL, MaxNumberOfMessages=1, WaitTimeSeconds=2)
        if 'Messages' in response:
            for message in response['Messages']:
                body = json.loads(message['Body'])
                if body['filename'] == filename:
                    sqs.delete_message(QueueUrl=RESPONSE_QUEUE_URL, ReceiptHandle=message['ReceiptHandle'])
                    return body['classification_result']

# Get the current length of the request queue
def get_queue_length():
    response = sqs.get_queue_attributes(
        QueueUrl=REQUEST_QUEUE_URL,
        AttributeNames=['ApproximateNumberOfMessages']
    )
    return int(response['Attributes']['ApproximateNumberOfMessages'])

# Get the current number of running App Tier instances
def get_running_instances():
    instances = ec2.describe_instances(Filters=[
        {'Name': 'tag:Name', 'Values': ['app-tier-instance-*']},
        {'Name': 'instance-state-name', 'Values': ['running']}
    ])
    return len(instances['Reservations'])

# Get the highest existing instance number to maintain sequential order
def get_highest_instance_number():
    instances = ec2.describe_instances(Filters=[
        {'Name': 'tag:Name', 'Values': ['app-tier-instance-*']}
    ])
    instance_numbers = []
    for reservation in instances['Reservations']:
        for instance in reservation['Instances']:
            for tag in instance.get('Tags', []):
                if tag['Key'] == 'Name':
                    # Extract the instance number from the name (e.g., 'app-tier-instance-5' -> 5)
                    instance_name = tag['Value']
                    if instance_name.startswith('app-tier-instance-'):
                        try:
                            number = int(instance_name.split('-')[-1])
                            instance_numbers.append(number)
                        except ValueError:
                            pass
    if instance_numbers:
        return max(instance_numbers)
    return 0  # If no instances are found, start from 0

# Launch a new EC2 instance for the App Tier
def launch_instance():
    # Get the next available instance number
    highest_instance_number = get_highest_instance_number()
    new_instance_number = highest_instance_number + 1

    user_data_script = """#!/bin/bash
    cd /home/ubuntu/CSE546-Cloud-Computing/model
    nohup python3 app_tier.py > /home/ubuntu/app_tier_log.txt 2>&1 &
    """
    
    ec2.run_instances(
        ImageId=AMI_ID,
        InstanceType='t2.micro',  # Adjust based on your needs
        MinCount=1,
        MaxCount=1,
        # KeyName='your-keypair-name',  # Replace with your keypair name for SSH access if needed
        IamInstanceProfile={'Name': IAM_ROLE},  # Attach the IAM role to allow SQS/S3 access
        SecurityGroupIds=[SECURITY_GROUP_ID],  # Attach the security group
        TagSpecifications=[{
            'ResourceType': 'instance',
            'Tags': [{'Key': 'Name', 'Value': f'app-tier-instance-{new_instance_number}'}]
        }],
        UserData=user_data_script  # Ensure the app_tier.py script runs on startup
    )
    print(f"Launched new instance: app-tier-instance-{new_instance_number}")

# Terminate an EC2 instance
def terminate_instance(instance_id):
    ec2.terminate_instances(InstanceIds=[instance_id])

# Auto-scaling logic to adjust the number of App Tier instances
def scale_app_tier():
    queue_length = get_queue_length()
    running_instances = get_running_instances()

    # Scale up if there are more messages than running instances and below max limit
    if queue_length > running_instances and running_instances < 20:
        launch_instance()
    # Scale down if no messages and there are running instances
    elif queue_length == 0 and running_instances > 0:
        instances = ec2.describe_instances(Filters=[
            {'Name': 'tag:Name', 'Values': ['app-tier-instance-*']},
            {'Name': 'instance-state-name', 'Values': ['running']}
        ])
        if instances['Reservations']:
            instance_id = instances['Reservations'][-1]['Instances'][0]['InstanceId']
            terminate_instance(instance_id)
            print(f"Terminated instance {instance_id}")

# Periodically call the scale_app_tier() function to auto-scale the App Tier
def run_scaling():
    while True:
        scale_app_tier()
        time.sleep(2)  # Check every minute

# Start a background thread to run the auto-scaling logic
if __name__ == '__main__':
    scaling_thread = threading.Thread(target=run_scaling)
    scaling_thread.start()
    
    app.run(host='0.0.0.0', port=8080)

#!/bin/bash
# The Lazy Rebalancer — AWS deployment (Free Tier friendly). Needs AWS CLI configured.
set -e
REGION=${AWS_REGION:-us-east-1}
APP=lazyrebalancer

echo "=== 1) IAM role for Lambda (logs + Bedrock) ==="
aws iam create-role --role-name ${APP}-role --assume-role-policy-document '{
  "Version":"2012-10-17","Statement":[{"Effect":"Allow",
  "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name ${APP}-role \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam put-role-policy --role-name ${APP}-role --policy-name ${APP}-bedrock \
  --policy-document '{"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Action":["bedrock:InvokeModel","bedrock:Converse"],"Resource":"*"}]}'
echo "waiting ~12s for role propagation"; sleep 12
ROLE_ARN=$(aws iam get-role --role-name ${APP}-role --query Role.Arn --output text)

echo "=== 2) Lambda function + public Function URL (CORS) ==="
cd lambda && zip -q ../function.zip lambda_function.py && cd ..
aws lambda create-function --region $REGION --function-name $APP \
  --runtime python3.12 --handler lambda_function.handler \
  --zip-file fileb://function.zip --role "$ROLE_ARN" --timeout 20 --memory-size 256
aws lambda create-function-url-config --region $REGION --function-name $APP \
  --auth-type NONE --cors 'AllowOrigins=*,AllowMethods=*,AllowHeaders=*'
aws lambda add-permission --region $REGION --function-name $APP \
  --statement-id public-url --action lambda:InvokeFunctionUrl \
  --principal '*' --function-url-auth-type NONE
FURL=$(aws lambda get-function-url-config --region $REGION --function-name $APP \
  --query FunctionUrl --output text)
echo ""
echo ">>> Function URL: $FURL"
echo ">>> Paste it into web/index.html as API_URL, then run step 3."
echo ""

echo "=== 3) S3 static website for the frontend ==="
BUCKET=${APP}-web-$RANDOM$RANDOM
aws s3 mb s3://$BUCKET --region $REGION
aws s3 website s3://$BUCKET --index-document index.html
aws s3api put-public-access-block --bucket $BUCKET \
  --public-access-block-configuration BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false
aws s3api put-bucket-policy --bucket $BUCKET --policy '{"Version":"2012-10-17",
  "Statement":[{"Effect":"Allow","Principal":"*","Action":"s3:GetObject",
  "Resource":"arn:aws:s3:::'$BUCKET'/*"}]}'
aws s3 cp web/index.html s3://$BUCKET/index.html --content-type text/html
echo ""
echo ">>> Live app: http://$BUCKET.s3-website-$REGION.amazonaws.com"

# Mandatory CloudFormation Template Invariants

- **Parameters:** `RunId` (`^[A-Za-z][A-Za-z0-9]{2,23}$`), `SandboxConfirm` (`AllowedValues: ["yes-sandbox"]`), `RegionPin` (`us-west-2`, `us-east-1`), and lowercase `BucketSuffix` (`^[a-z0-9]{3,24}$`) whenever naming S3, S3 Tables, or S3 Vectors buckets.
- **S3 Buckets:** `BucketEncryption`, `OwnershipControls: BucketOwnerEnforced`, all 4 `PublicAccessBlockConfiguration` booleans `true`, 1-day `LifecycleConfiguration` + `AbortIncompleteMultipartUpload`, `DeletionPolicy: Delete`, and a companion TLS-only `AWS::S3::BucketPolicy` denying `aws:SecureTransport: false`.
- **Lambda Functions:** `LoggingConfig: {LogFormat: JSON}`, `TracingConfig: {Mode: PassThrough}`, `EXECUTION_MODE: aws` when dual-mode, explicit `LogGroup` (`RetentionInDays <= 7`, `DeletionPolicy: Delete`), and exact `Handler:` matching `src/*.py`.
- **DynamoDB Tables:** `BillingMode: PAY_PER_REQUEST`, `SSESpecification: {SSEEnabled: true}`, `TimeToLiveSpecification: {AttributeName: ttl, Enabled: true}`, `DeletionPolicy: Delete`.
- **IAM Roles:** Separate least-privilege roles per actor; zero `*` actions, zero `:root` trusts, zero `AdministratorAccess`/`PowerUserAccess`; include `aws:SourceAccount` on service trust policies; never double `:*` on `!GetAtt LogGroup.Arn`.
- **Prose hygiene:** Zero em-dashes or en-dashes in descriptions or comments.

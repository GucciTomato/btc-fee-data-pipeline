output "data_bucket" {
  value = aws_s3_bucket.data.bucket
}

output "instance_id" {
  value = aws_instance.node.id
}

output "connect" {
  value = "aws ssm start-session --target ${aws_instance.node.id}"
}

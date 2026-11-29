# Default VPC, one fixed subnet: the data volume must be in the same AZ as the instance
data "aws_subnet" "default" {
  availability_zone = var.availability_zone
  default_for_az    = true
}

# No inbound ports: the node only connects outwards, access via Session Manager
resource "aws_security_group" "node" {
  name   = "btc-node"
  vpc_id = data.aws_subnet.default.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

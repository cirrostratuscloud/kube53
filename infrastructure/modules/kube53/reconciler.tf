# ---------------------------------------------------------------------------
# The controller manager: Route53 health check -> API Gateway -> apiserver Lambda
# -> (async invoke) reconciler Lambda. The reconciler runs every phase in one
# invocation and guards itself with the `is_reconciling` Route53 record (see
# src/reconciler/lock.py), so concurrent pings never overlap runs.
# ---------------------------------------------------------------------------

# Async invokes retry twice by default. A failed run is simply redone on the
# next ping, so retries would only create overlapping, lock-skipped invocations.
resource "aws_lambda_function_event_invoke_config" "reconciler" {
  function_name          = aws_lambda_function.reconciler.function_name
  maximum_retry_attempts = 0
}

# The tick. Route53 health checkers (~15 of them, worldwide) GET
# https://api.<cluster-domain>/healthz/reconcile every `request_interval`
# seconds. The apiserver Lambda answers that unauthenticated path by invoking
# the reconciler, so the DNS service drives the control loop.
resource "aws_route53_health_check" "tick" {
  type              = "HTTPS"
  fqdn              = "api.${var.cluster_domain}"
  port              = 443
  resource_path     = "/healthz/reconcile"
  request_interval  = 30
  failure_threshold = 3
  enable_sni        = true
  tags = merge(local.tags, {
    Name = "${var.name}-reconcile-tick"
  })
  depends_on = [aws_route53_record.api, aws_apigatewayv2_api_mapping.api]
}

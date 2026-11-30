output "api_endpoint" {
  description = "kube53 apiserver endpoint (custom domain) kubectl talks to."
  value       = "https://api.${var.cluster_domain}"
  # The value is a plain string, so without this nothing that consumes the
  # endpoint (kubeconfig, kubectl apply) would wait for the API to exist.
  depends_on = [
    aws_apigatewayv2_route.proxy,
    aws_apigatewayv2_stage.default,
    aws_apigatewayv2_api_mapping.api,
    aws_lambda_permission.apigw,
    aws_route53_record.api,
  ]
}

output "api_gateway_endpoint" {
  description = "Raw API Gateway endpoint (before custom domain / DNS propagation)."
  value       = aws_apigatewayv2_api.apiserver.api_endpoint
  # Usable as soon as the route, stage and Lambda permission exist. Needs no DNS,
  # so scripts can use it to avoid resolver caches for api.<cluster-domain>.
  depends_on = [
    aws_apigatewayv2_route.proxy,
    aws_apigatewayv2_stage.default,
    aws_lambda_permission.apigw,
  ]
}

output "apiserver_function" {
  value = aws_lambda_function.apiserver.function_name
}

output "reconciler_function" {
  value = aws_lambda_function.reconciler.function_name
}

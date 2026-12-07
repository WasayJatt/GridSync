# Networking module

Owner: Ali Shoaib.

Implement gRPC server/client wrappers from `proto/gridsync.proto`.

Generate Python stubs from the repository root:

```bash
python -m grpc_tools.protoc -I proto --python_out=src/gridsync/networking --grpc_python_out=src/gridsync/networking proto/gridsync.proto
```

Check generated imports after generation and document the exact generation command in the pull request.

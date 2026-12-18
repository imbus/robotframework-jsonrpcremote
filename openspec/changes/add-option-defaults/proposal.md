# Proposal

## Why

The options of the client, such as `rpc_connect_retry_timeout`, can only be given in each import of `JsonRpcRemote`. To change one for all imports, such as a longer connect retry in CI or `rpc_scope=TEST` for a whole project, every import of every suite has to be changed or has to name a variable for it. The server already takes the defaults of its options from environment variables; the client should, too.

## What Changes

- **Defaults from the environment:** an option that an import does not give takes its value from an environment variable, if it is set, and else its built-in default:

  | Option                       | Environment variable                   | Built-in default |
  | ---------------------------- | -------------------------------------- | ---------------- |
  | `rpc_timeout`                | `ROBOT_JSONRPC_TIMEOUT`                | 10 seconds       |
  | `rpc_scope`                  | `ROBOT_JSONRPC_SCOPE`                  | `SUITE`          |
  | `rpc_connect_retry_timeout`  | `ROBOT_JSONRPC_CONNECT_RETRY_TIMEOUT`  | 0, off           |
  | `rpc_connect_retry_interval` | `ROBOT_JSONRPC_CONNECT_RETRY_INTERVAL` | 1 second         |
  | `rpc_pickles`                | `ROBOT_JSONRPC_PICKLES`                | on               |
  | `rpc_client_scopes`          | `ROBOT_JSONRPC_CLIENT_SCOPES`          | on               |

- **The import goes first:** a value in the import takes precedence over the environment, so a single import can still differ.
- **An invalid value fails the import** before the client connects, with an error that names the environment variable.
- **Two variables for both sides:** `ROBOT_JSONRPC_PICKLES` and `ROBOT_JSONRPC_CLIENT_SCOPES` already set the defaults of the server options with the same meaning. A server that the client starts inherits the environment, so there they apply to both sides.
- **Tests:** unit tests for each option, and Robot tests with a nested run and with an invalid value.
- **Docs:** the references JsonRpcRemote arguments and Server, the guide Lost connections and connect retry, and the roadmap, with the `[env]` table of a `robot.toml` as the place to set them for a project.

Out of scope: a default for `uri` or for the library, and Robot Framework variables as a source (design decision 1).

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `client`: adds the environment variables as defaults of the client options, their precedence, and how an invalid value fails.

## Impact

- **Code:** `src/JsonRpcRemote/__init__.py`: the signature and the first lines of `JsonRpcRemote.__init__`, and the functions that convert the options.
- **Signature:** the options default to `None` there, which stands for "not given", so Libdoc shows `None` instead of the built-in defaults.
- **Users:** who already sets `ROBOT_JSONRPC_PICKLES` or `ROBOT_JSONRPC_CLIENT_SCOPES` in the environment of `robot`, for a server that the client starts, sets it for the client, too.
- **`share-sessions`,** the next planned change, shares a session between imports with the same options. With defaults for all imports, the imports need not repeat them to share one.

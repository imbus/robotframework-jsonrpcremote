FROM python:3.13-slim

# The server, with the dependencies of the library if it has any.
RUN pip install --no-cache-dir robotframework-jsonrpcremote-server

WORKDIR /libraries
COPY MyLibrary.py .

# All interfaces of the container: connections from outside the container do not
# arrive on its loopback address. `docker run --publish` decides who can connect.
EXPOSE 8271
CMD ["robot-jsonrpcremote-server", "--bind", "0.0.0.0", "--pythonpath", "/libraries", "MyLibrary"]

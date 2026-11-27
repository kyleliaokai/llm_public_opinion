from contextlib import contextmanager
from typing import Iterator

import paramiko

from app.core.config import Settings


@contextmanager
def publication_connection(settings: Settings) -> Iterator[paramiko.SSHClient]:
    if not settings.publication_ssh_host or not settings.publication_ssh_user:
        raise ValueError("请在 .env 中填写 PUBLICATION_SSH_HOST 和 PUBLICATION_SSH_USER")
    with paramiko.SSHClient() as client:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(settings.publication_ssh_host, port=settings.publication_ssh_port,
                       username=settings.publication_ssh_user, password=settings.publication_ssh_password,
                       look_for_keys=False, allow_agent=False, timeout=settings.publication_ssh_timeout,
                       banner_timeout=settings.publication_ssh_timeout, auth_timeout=settings.publication_ssh_timeout)
        yield client

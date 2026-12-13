FROM python:3.11-slim
RUN useradd -m -u 1000 cogito && mkdir /agent && chown cogito /agent
COPY seed/cogito.py /seed/cogito.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
USER cogito
WORKDIR /agent
ENV PATH="/home/cogito/.local/bin:${PATH}"
ENTRYPOINT ["/entrypoint.sh"]

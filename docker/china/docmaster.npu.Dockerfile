FROM quay.m.daocloud.io/ascend/vllm-ascend:v0.11.0

RUN apt-get update && \
    apt-get install -y \
        fonts-noto-core \
        fonts-noto-cjk \
        fontconfig \
        libgl1 \
        libglib2.0-0 && \
    fc-cache -fv && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /opt/docmaster

COPY . /opt/docmaster

RUN python3 -m pip install -U pip -i https://mirrors.aliyun.com/pypi/simple && \
    python3 -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple && \
    python3 -m pip install . -i https://mirrors.aliyun.com/pypi/simple && \
    python3 -m pip cache purge

RUN TORCH_DEVICE_BACKEND_AUTOLOAD=0 /bin/bash -c "docmaster-models-download -s modelscope -m all"

ENTRYPOINT ["/bin/bash", "-c", "export DOCMASTER_MODEL_SOURCE=local && exec \"$@\"", "--"]

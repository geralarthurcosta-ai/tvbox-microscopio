"""Prepara uma imagem (boot ou recovery) da estação para passar no verified boot (AVB) do U-Boot da box.

A vbmeta original desta box é assinada com a chave de teste pública do AOSP (testkey_rsa4096).
O script:
  1. põe o rodapé AVB (hash, sem assinatura) na imagem, no tamanho da partição;
  2. gera uma vbmeta nova idêntica à original, trocando só o descritor de hash da partição escolhida;
  3. assina com a mesma chave pública de teste e confere a assinatura e o hash.

Uso: python -E -s avb_particao.py <avbtool_dir> <vbmeta_base> <imagem> <saida_imagem> <saida_vbmeta> <boot|recovery>
"""
import shutil
import subprocess
import sys

AVB_DIR, VBMETA_ORIG, RECOVERY_IN, RECOVERY_OUT, VBMETA_OUT, PARTICAO = sys.argv[1:7]
sys.path.insert(0, AVB_DIR)
import avbtool  # noqa: E402

TAMANHO_PARTICAO = 32 * 1024 * 1024  # boot e recovery têm 32 MiB nesta box
CHAVE = f"{AVB_DIR}/keys/testkey_rsa4096.pem"

avb = avbtool.Avb()

# 1. Rodapé de hash na imagem nova (mesmo salt da original, só por organização)
_, _, descs_orig, _ = avb._parse_image(avbtool.ImageHandler(VBMETA_ORIG, read_only=True))
salt = next(d for d in descs_orig
            if isinstance(d, avbtool.AvbHashDescriptor) and d.partition_name == PARTICAO).salt.hex()
shutil.copyfile(RECOVERY_IN, RECOVERY_OUT)
# Pela linha de comando do avbtool: a assinatura posicional de add_hash_footer muda entre versões.
subprocess.run([sys.executable, "-E", "-s", f"{AVB_DIR}/avbtool.py", "add_hash_footer",
                "--image", RECOVERY_OUT, "--partition_size", str(TAMANHO_PARTICAO),
                "--partition_name", PARTICAO, "--hash_algorithm", "sha256", "--salt", salt],
               check=True)

_, _, descs_rec, _ = avb._parse_image(avbtool.ImageHandler(RECOVERY_OUT, read_only=True))
novo = next(d for d in descs_rec if isinstance(d, avbtool.AvbHashDescriptor))

# 2. Vbmeta nova: mesmos descritores, com o da partição escolhida substituído
descs = [novo if isinstance(d, avbtool.AvbHashDescriptor) and d.partition_name == PARTICAO else d
         for d in descs_orig]
blob = avb._generate_vbmeta_blob(
    algorithm_name="SHA256_RSA4096", key_path=CHAVE, public_key_metadata_path=None,
    descriptors=descs, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
    rollback_index=0, flags=0, rollback_index_location=0, props=None, props_from_file=None,
    kernel_cmdlines=None, setup_rootfs_from_kernel=False, ht_desc_to_setup=None,
    include_descriptors_from_image=None, signing_helper=None, signing_helper_with_files=None,
    release_string=None, append_to_release_string=None, required_libavb_version_minor=0)
with open(VBMETA_OUT, "wb") as f:
    f.write(blob)

# 3. Conferências
_, hdr, descs_novos, _ = avb._parse_image(avbtool.ImageHandler(VBMETA_OUT, read_only=True))
nomes = [getattr(d, "partition_name", type(d).__name__) for d in descs_novos]
print("descritores na vbmeta nova:", nomes)
assert len(descs_novos) == len(descs_orig), "número de descritores mudou"
rec = next(d for d in descs_novos if getattr(d, "partition_name", "") == PARTICAO)
print(f"{PARTICAO}: tamanho {rec.image_size}, digest {rec.digest.hex()}")
# Assinatura: confere o RSA (PKCS#1 v1.5 + SHA-256) em Python puro, sem depender do openssl,
# e se a chave embutida é a testkey_rsa4096. A mesma conferência roda antes na vbmeta original.
import hashlib  # noqa: E402

DIGESTINFO_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")
chave = avbtool.RSAPublicKey(CHAVE)


def confere_assinatura(caminho: str) -> None:
    with open(caminho, "rb") as f:
        dados = f.read()
    h = avbtool.AvbVBMetaHeader(dados[:256])
    auth = dados[256:256 + h.authentication_data_block_size]
    aux = dados[256 + h.authentication_data_block_size:
                256 + h.authentication_data_block_size + h.auxiliary_data_block_size]
    assert aux[h.public_key_offset:h.public_key_offset + h.public_key_size] == chave.encode(), \
        f"{caminho}: chave pública embutida não é a testkey_rsa4096"
    sig = int.from_bytes(auth[h.signature_offset:h.signature_offset + h.signature_size], "big")
    em = pow(sig, chave.exponent, chave.modulus).to_bytes(h.signature_size, "big")
    hash_ = hashlib.sha256(dados[:256] + aux).digest()
    esperado = b"\x00\x01" + b"\xff" * (h.signature_size - 3 - len(DIGESTINFO_SHA256) - 32) \
        + b"\x00" + DIGESTINFO_SHA256 + hash_
    assert em == esperado, f"{caminho}: assinatura RSA inválida"
    assert auth[h.hash_offset:h.hash_offset + h.hash_size] == hash_, f"{caminho}: hash do bloco auth"
    print(f"assinatura OK: {caminho}")


confere_assinatura(VBMETA_ORIG)   # valida o próprio verificador
confere_assinatura(VBMETA_OUT)

# Hash: sha256(salt || primeiros image_size bytes da imagem) tem que bater com o descritor.
with open(RECOVERY_OUT, "rb") as f:
    conteudo = f.read(rec.image_size)
assert hashlib.sha256(rec.salt + conteudo).digest() == rec.digest, f"hash da {PARTICAO} não bate"
print("assinatura da vbmeta nova (testkey_rsa4096) e hash da {PARTICAO}: OK".format(PARTICAO=PARTICAO))

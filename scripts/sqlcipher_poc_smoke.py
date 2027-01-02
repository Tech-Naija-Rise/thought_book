"""Entry point used to test SQLCipher inside a frozen Windows executable."""

from sqlcipher_poc import run_smoke


if __name__ == "__main__":
    version = run_smoke()
    print(f"SQLCIPHER_POC_OK sqlcipher={version}")

"""
Generate a new EOA wallet for Polymarket trading.
Run once: python scripts/setup_wallet.py
Save the output to your .env file.
"""
import sys
import os

# allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from eth_account import Account

Account.enable_unaudited_hdwallet_features()


def generate_wallet() -> dict:
    acct = Account.create()
    return {
        "address": acct.address,
        "private_key": acct.key.hex(),
    }


def print_setup_instructions(wallet: dict):
    sep = "─" * 60
    print(f"\n{sep}")
    print("  NEW POLYMARKET EOA WALLET GENERATED")
    print(sep)
    print(f"  Address    : {wallet['address']}")
    print(f"  Private Key: {wallet['private_key']}")
    print(f"\n  ⚠  SAVE THESE TO YOUR .env FILE AND NEVER SHARE THEM")
    print(sep)
    print("\n  Next steps:")
    print("  1. Add to .env:")
    print(f"       POLY_PRIVATE_KEY={wallet['private_key']}")
    print("\n  2. Fund with MATIC (gas) on Polygon network (~$1 worth)")
    print("       Bridge: https://wallet.polygon.technology/")
    print("\n  3. Fund with USDC on Polygon network")
    print("       Bridge USDC from Ethereum → Polygon, or buy directly on Polygon")
    print("       Contract: 0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174")
    print("\n  4. Run: python scripts/setup_wallet.py --approve")
    print("       (sets USDC allowance so Polymarket can move your funds)")
    print(f"\n{sep}\n")


def approve_usdc(private_key: str):
    """Set USDC allowance on Polymarket exchange contracts."""
    try:
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import ApiCreds

        host = os.getenv("POLY_HOST", "https://clob.polymarket.com")
        chain_id = int(os.getenv("POLY_CHAIN_ID", "137"))

        client = ClobClient(host, key=private_key, chain_id=chain_id)

        print("Deriving API credentials from wallet...")
        creds = client.create_or_derive_api_creds()
        client.set_api_creds(creds)

        print("Setting USDC allowances on exchange contracts...")
        client.update_agent_auth()

        print("\n✓ API credentials derived successfully.")
        print(f"  API Key   : {creds.api_key}")
        print(f"  Secret    : {creds.api_secret}")
        print(f"  Passphrase: {creds.api_passphrase}")
        print("\nAdd these to your .env:")
        print(f"  POLY_API_KEY={creds.api_key}")
        print(f"  POLY_SECRET={creds.api_secret}")
        print(f"  POLY_PASSPHRASE={creds.api_passphrase}")

    except ImportError:
        print("ERROR: py-clob-client not installed. Run: pip install py-clob-client")
    except Exception as e:
        print(f"ERROR during approval: {e}")
        print("Make sure your wallet is funded with MATIC for gas before running --approve")


if __name__ == "__main__":
    if "--approve" in sys.argv:
        from dotenv import load_dotenv
        load_dotenv()
        key = os.getenv("POLY_PRIVATE_KEY")
        if not key:
            print("ERROR: POLY_PRIVATE_KEY not set in .env")
            sys.exit(1)
        approve_usdc(key)
    else:
        wallet = generate_wallet()
        print_setup_instructions(wallet)

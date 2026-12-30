"""Check or create Open WebUI SSM parameters without overwriting existing values."""

import argparse
import getpass
import secrets

PREFIX = '/homelab/open-webui/'
PARAMETERS = ('WEBUI_SECRET_KEY', 'WEBUI_ADMIN_EMAIL', 'WEBUI_ADMIN_PASSWORD')


def ensure_parameters(client, *, create=False, admin_email=None, password_reader=None):
    missing = []
    for key in PARAMETERS:
        name = PREFIX + key
        try:
            parameter = client.get_parameter(Name=name, WithDecryption=False)['Parameter']
        except client.exceptions.ParameterNotFound:
            missing.append(key)
            print(f'{name}: missing')
            continue
        if parameter['Type'] != 'SecureString':
            raise SystemExit(f'{name}: expected SecureString; refusing to overwrite')
        print(f'{name}: exists, unchanged')

    if not create or not missing:
        return

    # Collect all inputs before creating any parameters.
    values = {}
    if 'WEBUI_ADMIN_EMAIL' in missing:
        if not admin_email or '@' not in admin_email or any(c.isspace() for c in admin_email):
            raise SystemExit('Use --admin-email with a valid administrator email address')
        values['WEBUI_ADMIN_EMAIL'] = admin_email
    if 'WEBUI_ADMIN_PASSWORD' in missing:
        reader = password_reader or getpass.getpass
        password = reader('Initial admin password: ')
        confirmation = reader('Confirm initial admin password: ')
        if password != confirmation:
            raise SystemExit('Passwords do not match; no parameters were created')
        if len(password) < 12:
            raise SystemExit('Use at least 12 characters; no parameters were created')
        values['WEBUI_ADMIN_PASSWORD'] = password
    if 'WEBUI_SECRET_KEY' in missing:
        values['WEBUI_SECRET_KEY'] = secrets.token_urlsafe(48)

    for key in missing:
        client.put_parameter(Name=PREFIX + key, Value=values[key],
                             Type='SecureString', Overwrite=False)
        print(f'{PREFIX + key}: created SecureString')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='homelab-eso')
    parser.add_argument('--region', default='ap-northeast-2')
    parser.add_argument('--admin-email')
    parser.add_argument('--create', action='store_true')
    args = parser.parse_args()
    try:
        import boto3
        from botocore.exceptions import ClientError
    except ModuleNotFoundError:
        raise SystemExit('boto3 is required; install it in a Python virtual environment') from None
    client = boto3.Session(profile_name=args.profile, region_name=args.region).client('ssm')
    try:
        ensure_parameters(client, create=args.create, admin_email=args.admin_email)
    except ClientError as exc:
        raise SystemExit(f"SSM request failed: {exc.response['Error']['Code']}") from None


if __name__ == '__main__':
    main()

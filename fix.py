import hashlib
import random
import re
import curl_cffi.requests
import base64
import json
import os
import time
import ecdsa
from datetime import date, timedelta
from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.PublicKey import RSA
from loguru import logger
import sys
from rich.console import Console

console = Console()
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
    colorize=True
)

def get_input(prompt):
    console.print(f"[cyan1]{prompt}[/cyan1]", end='')
    return input()

def get_date_of_birth():
    today = date.today()
    dob = today.replace(year=today.year - 13) + timedelta(days=2)
    birthdate = {
        'birthMonth': dob.month,
        'birthDay': dob.day,
        'birthYear': dob.year
    }
    logger.info(f"birthday: {dob.month}/{dob.day}/{dob.year}")
    return birthdate

def json_stringify(data) -> str:
    return json.dumps(data, separators=(',', ':'), ensure_ascii=False)

class RobloxSession:
    def __init__(self, roblosecurity, password):
        logger.info("starting")
        
        self.session = curl_cffi.requests.Session(impersonate="chrome131")
        self.session.cookies = {'.ROBLOSECURITY': roblosecurity}
        self.password = password
        self.csrf_token = None
        
        self.session.headers.update({
            'accept-language': 'en-US,en;q=0.9',
            'origin': 'https://www.roblox.com',
            'referer': 'https://www.roblox.com/',
            'sec-ch-ua': '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'same-site',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'
        })
        
        logger.success("session ready")
        
    def set_birthdate(self):
        logger.info("initial set")
        
        if not self.csrf_token:
            resp = self.session.get('https://www.roblox.com/home')
            
            if 'name="csrf-token" data-token="' in resp.text:
                self.csrf_token = resp.text.split('name="csrf-token" data-token="')[1].split('"')[0]
            else:
                test_resp = self.session.post('https://auth.roblox.com/v2/login', json={})
                self.csrf_token = test_resp.headers.get('x-csrf-token')
            
            if not self.csrf_token:
                logger.error("no csrf token")
                return False
                
            logger.success("got csrf token")
        
        headers = {
            'x-csrf-token': self.csrf_token,
            'content-type': 'application/json;charset=UTF-8',
            'accept': 'application/json, text/plain, */*'
        }
        
        bd_payload = get_date_of_birth()
        
        resp = self.session.post('https://users.roblox.com/v1/birthdate', headers=headers, json=bd_payload)
        
        if resp.status_code == 200:
            logger.success("birthday set")
            return True
        
        if resp.status_code == 403 and 'token' in resp.text.lower():
            self.csrf_token = resp.headers.get('x-csrf-token')
            headers['x-csrf-token'] = self.csrf_token
            logger.info("refreshing token")
            resp = self.session.post('https://users.roblox.com/v1/birthdate', headers=headers, json=bd_payload)
        
        challenge_metadata = resp.headers.get('rblx-challenge-metadata')
        if not challenge_metadata:
            logger.error(f"request failed: {resp.status_code}")
            return False
        
        challenge_type = resp.headers.get('rblx-challenge-type')
        logger.info(f"challenge: {challenge_type}")
        
        if challenge_type != 'chef':
            logger.error(f"unsupported challenge: {challenge_type}")
            return False
        
        try:
            metadata = json.loads(base64.b64decode(challenge_metadata).decode())
            logger.success("decoded challenge")
        except Exception as e:
            logger.error(f"decode failed: {e}")
            return False
        
        challenge_id_first = metadata['challengeId']
        user_id = metadata['userId']
        script_identifiers = metadata['scriptIdentifiers']
        
        logger.info(f"user id: {user_id}")
        
        prelude_resp = self.session.get("https://apis.roblox.com/rotating-client-service/v1/prelude/latest", headers=headers)
        nonce = prelude_resp.text.split('ChefScript.prelude.nonce="', 1)[-1].split('"', 1)[0]
        logger.success("got nonce")
        
        signing_key = ecdsa.SigningKey.generate(curve=ecdsa.NIST256p, hashfunc=hashlib.sha256)
        exported_verifying_key = base64.b64encode(signing_key.get_verifying_key().to_der()).decode()
        
        register_payload = {
            'identifier': nonce,
            'key': exported_verifying_key
        }
        
        self.session.post("https://apis.roblox.com/rotating-client-service/v1/register", 
                         headers=headers, data=json_stringify(register_payload))
        
        self.session.get("https://apis.roblox.com/rotating-client-service/v1/defer/raven?pathname=%2Fes%2Fhome", 
                        headers=headers)
        
        expected_symbols = []
        logger.info(f"fetching {len(script_identifiers)} symbols")
        
        for identifier in script_identifiers:
            resp = self.session.get(
                f'https://apis.roblox.com/rotating-client-service/v1/fetch?challengeId={challenge_id_first}&identifier={identifier}',
                headers=headers
            )
            
            if resp.status_code != 200:
                logger.error(f"script fetch failed: {resp.status_code}")
                return False
            
            try:
                decoded_js = base64.b64decode(resp.text).decode()
                expected_symbol = decoded_js.split('const expectedSymbol="', 1)[-1].split('"', 1)[0]
                rsa_key = decoded_js.split('produceProtectedPayload("', 1)[-1].split('"', 1)[0]
                
                expected_symbols.append([expected_symbol, rsa_key])
                
            except Exception as e:
                logger.error(f"script parse failed: {e}")
                return False
        
        if len(expected_symbols) < 2:
            logger.error("not enough scripts")
            return False
        
        logger.info("submitting")
        
        for expected_symbol, rsa_key in expected_symbols:
            payload_data = {
                "symbolEntry": expected_symbol,
                "events": [
                    "{\"audio\":{\"sampleHash\":1168.9068228197468,\"oscillator\":\"sine\",\"maxChannels\":1,\"channelCountMode\":\"max\"},\"canvas\":{\"commonImageDataHash\":\"178638c684842f30cc1fbaa1bfa16c0f\"},\"fonts\":\"{\\\"Arial Black\\\":531.9140625,\\\"Calibri\\\":420.046875,\\\"Candara\\\":435.4453125,\\\"Comic Sans MS\\\":462.4453125,\\\"Constantia\\\":469.86328125,\\\"Courier\\\":432.0703125,\\\"Courier New\\\":432.0703125,\\\"Franklin Gothic Medium\\\":431.82421875,\\\"Georgia\\\":475.2421875,\\\"Impact\\\":395.54296875,\\\"Lucida Console\\\":433.828125,\\\"Lucida Sans Unicode\\\":472.0078125,\\\"Segoe Print\\\":514.30078125,\\\"Segoe Script\\\":525.234375,\\\"Segoe UI\\\":450,\\\"Tahoma\\\":432.45703125,\\\"Trebuchet MS\\\":428.90625,\\\"Verdana\\\":486.5625}\",\"hardware\":{\"videocard\":{\"vendor\":\"WebKit\",\"renderer\":\"WebKit WebGL\",\"version\":\"WebGL 1.0 (OpenGL ES 2.0 Chromium)\",\"shadingLanguageVersion\":\"WebGL GLSL ES 1.0 (OpenGL ES GLSL ES 1.0 Chromium)\"},\"architecture\":255,\"deviceMemory\":\"8\",\"jsHeapSizeLimit\":4294705152},\"locales\":{\"languages\":\"en-US\",\"timezone\":\"Asia/Yekaterinburg\"},\"permissions\":{\"accelerometer\":\"granted\",\"backgroundFetch\":\"granted\",\"backgroundSync\":\"granted\",\"camera\":\"prompt\",\"clipboardRead\":\"prompt\",\"clipboardWrite\":\"granted\",\"displayCapture\":\"prompt\",\"gyroscope\":\"granted\",\"geolocation\":\"prompt\",\"localFonts\":\"prompt\",\"magnetometer\":\"granted\",\"microphone\":\"prompt\",\"midi\":\"prompt\",\"notifications\":\"prompt\",\"paymentHandler\":\"granted\",\"persistentStorage\":\"prompt\",\"storageAccess\":\"granted\",\"windowManagement\":\"prompt\"},\"plugins\":{\"plugins\":\"[\\\"PDF Viewer|internal-pdf-viewer|Portable Document Format\\\",\\\"Chrome PDF Viewer|internal-pdf-viewer|Portable Document Format\\\",\\\"Chromium PDF Viewer|internal-pdf-viewer|Portable Document Format\\\",\\\"Microsoft Edge PDF Viewer|internal-pdf-viewer|Portable Document Format\\\",\\\"WebKit built-in PDF|internal-pdf-viewer|Portable Document Format\\\"]\"},\"screen\":{\"is_touchscreen\":false,\"maxTouchPoints\":0,\"colorDepth\":24,\"mediaMatches\":[\"prefers-contrast: no-preference\",\"any-hover: hover\",\"any-pointer: fine\",\"pointer: fine\",\"hover: hover\",\"update: fast\",\"prefers-reduced-motion: no-preference\",\"prefers-reduced-transparency: no-preference\",\"scripting: enabled\",\"forced-colors: none\"]},\"system\":{\"platform\":\"Win32\",\"cookieEnabled\":true,\"productSub\":\"20030107\",\"product\":\"Gecko\",\"useragent\":\"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36\",\"hardwareConcurrency\":16,\"browser\":{\"name\":\"Chrome\",\"version\":\"141.0\"},\"applePayVersion\":0},\"webgl\":{\"commonImageHash\":\"3a4ed1c6378f68583893dd719f84f6c9\"},\"math\":{\"acos\":1.0471975511965979,\"asin\":-9.614302481290016e-17,\"atan\":4.578239276804769e-17,\"cos\":-4.854249971455313e-16,\"cosh\":1.9468519159297506,\"e\":2.718281828459045,\"largeCos\":0.7639704044417283,\"largeSin\":-0.6452512852657808,\"largeTan\":-0.8446024630198843,\"log\":6.907755278982137,\"pi\":3.141592653589793,\"sin\":-1.9461946644816207e-16,\"sinh\":-0.6288121810679035,\"sqrt\":1.4142135623730951,\"tan\":6.980860926542689e-14,\"tanh\":-0.39008295789884684},\"data_latency_ms\":229.5,\"extension_id\":\"\"}"
                ],
                "metrics": [],
                "nonce": nonce
            }
            
            payload_data["signature"] = base64.b64encode(signing_key.sign(f'{expected_symbol}|{nonce}'.encode())).decode()
            payload_data["preludeTamperedWith"] = False
            
            aes_key = os.urandom(32)
            iv = os.urandom(12)
            cipher = AES.new(aes_key, AES.MODE_GCM, iv)
            ciphertext, mac_tag = cipher.encrypt_and_digest(json_stringify(payload_data).encode())
            key_cipher = PKCS1_OAEP.new(RSA.import_key(base64.b64decode(rsa_key)))
            
            submit_payload = {
                'userId': user_id,
                'challengeId': challenge_id_first,
                'payloadV2': base64.b64encode(ciphertext + mac_tag).decode(),
                'params': {
                    'key': base64.b64encode(key_cipher.encrypt(aes_key)).decode(),
                    'iv': base64.b64encode(iv).decode()
                },
                'btid': metadata['browserTrackerId']
            }
            
            submit_resp = self.session.post(
                'https://apis.roblox.com/rotating-client-service/v1/submit',
                headers=headers,
                data=json_stringify(submit_payload)
            )
            
            logger.success(f"submitted: {submit_resp.status_code}")
        
        logger.info("continuing chef")
        continue_payload = {
            "challengeID": challenge_id_first,
            "challengeMetadata": json.dumps({
                "userId": user_id,
                "challengeId": challenge_id_first,
                "browserTrackerId": metadata["browserTrackerId"]
            }, separators=(",", ":")),
            "challengeType": "chef"
        }
        
        continue_resp = self.session.post('https://apis.roblox.com/challenge/v1/continue', 
                                         headers=headers, json=continue_payload)
        
        logger.info(f"continue response: {continue_resp.status_code}")
        
        if continue_resp.status_code != 200:
            logger.error(f"continue failed: {continue_resp.text[:200]}")
            return False
        
        continue_data_json = continue_resp.json()
        challenge_type = continue_data_json.get('challengeType')
        
        if challenge_type == 'blocksession':
            logger.error("session blocked")
            return False
        
        if challenge_type != 'twostepverification':
            logger.error(f"unsupported: {challenge_type}")
            return False
        
        logger.info("2sv")
        
        user_id, challenge_id = list(json.loads(continue_data_json["challengeMetadata"]).values())[:2]
        
        logger.info(f"challenge id: {challenge_id}")
        
        verify_data = json.dumps({
            "challengeId": challenge_id,
            "actionType": "Generic",
            "code": self.password
        }, separators=(",", ":"))
        
        verify_resp = self.session.post(
            f"https://twostepverification.roblox.com/v1/users/{user_id}/challenges/password/verify",
            headers=headers,
            data=verify_data
        )
        
        logger.info(f"verification response: {verify_resp.status_code}")
        
        if verify_resp.status_code != 200:
            logger.error(f"password verification failed: {verify_resp.text[:200]}")
            return False
        
        verification_token = verify_resp.json()["verificationToken"]
        logger.success(f"verification token obtained: {verification_token[:10]}...")
        
        logger.info("final continue request")
        
        final_continue_body = '{"challengeId":"CLID","challengeType":"twostepverification","challengeMetadata":"{\\"verificationToken\\":\\"TOKEN\\",\\"rememberDevice\\":false,\\"challengeId\\":\\"CLI2\\",\\"actionType\\":\\"Generic\\"}"}'.replace("CLID", challenge_id_first).replace("TOKEN", verification_token).replace("CLI2", challenge_id)
        
        final_continue_resp = self.session.post('https://apis.roblox.com/challenge/v1/continue',
                                               headers=headers, data=final_continue_body)
        
        logger.info(f"final continue response: {final_continue_resp.status_code}")
        logger.info(f"final continue body: {final_continue_resp.text[:300]}")
        
        if final_continue_resp.status_code != 200:
            logger.error("final continue failed")
            return False
        
        try:
            final_response = final_continue_resp.json()
            if final_response.get('challengeType') == 'blocksession':
                logger.error("session blocked after verification")
                return False
            
            if 'challengeType' in final_response and final_response['challengeType']:
                logger.warning(f"unsupported: {final_response.get('challengeType')}")
        except:
            pass
        
        logger.info("setting birthday")
        logger.info(f"challenge_id_first (chef): {challenge_id_first}")
        logger.info(f"challenge_id (2sv): {challenge_id}")
        logger.info(f"verification_token: {verification_token[:20]}...")
        
        challenge_metadata_b64 = base64.b64encode(json.dumps({
            "verificationToken": verification_token,
            "rememberDevice": False,
            "challengeId": challenge_id,
            "actionType": "Generic"
        }, separators=(",", ":")).encode()).decode()
        
        for attempt in range(3):
            logger.info(f"birthday attempt {attempt + 1}/3")
            
            birthdate_headers = {
                'host': 'users.roblox.com',
                'pragma': 'no-cache',
                'cache-control': 'no-cache',
                'rblx-challenge-metadata': challenge_metadata_b64,
                'sec-ch-ua-platform': '"Windows"',
                'x-csrf-token': self.csrf_token,
                'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36',
                'sec-ch-ua': '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
                'rblx-challenge-id': challenge_id_first,
                'rblx-challenge-type': 'chef',
                'sec-ch-ua-mobile': '?0',
                'accept': 'application/json, text/plain, */*',
                'content-type': 'application/json;charset=UTF-8',
                'x-retry-attempt': '1',
                'origin': 'https://www.roblox.com',
                'sec-fetch-site': 'same-site',
                'sec-fetch-mode': 'cors',
                'sec-fetch-dest': 'empty',
                'referer': 'https://www.roblox.com/',
                'accept-encoding': 'gzip, deflate, br, zstd',
                'accept-language': 'en-US,en;q=0.9',
                'priority': 'u=1, i'
            }
            
            final_bd_resp = self.session.post('https://users.roblox.com/v1/birthdate',
                                             headers=birthdate_headers,
                                             json=bd_payload)
            
            logger.info(f"final birthday response: {final_bd_resp.status_code}")
            
            if final_bd_resp.status_code == 200:
                logger.success("set birthday")
                return True
            else:
                logger.error(f"response: {final_bd_resp.text[:200]}")
                
                if "token" in final_bd_resp.text.lower():
                    new_csrf = final_bd_resp.headers.get('x-csrf-token')
                    if new_csrf:
                        self.csrf_token = new_csrf
                        logger.info("csrf token refreshed, retrying...")
                        continue
                
                logger.error("failed to set birthday")
        
        return False


def load_accounts_from_file(filename):
    accounts = []
    
    if not os.path.exists(filename):
        logger.error(f"file not found: {filename}")
        return accounts
    
    with open(filename, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    for line_num, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        
        parts = line.split(':', 2)
        if len(parts) == 3:
            password = parts[1].strip()
            cookie = parts[2].strip()
            accounts.append({
                'cookie': cookie,
                'password': password
            })
        else:
            logger.warning(f"skipping line {line_num}: invalid format")
    
    if accounts:
        logger.info(f"loaded {len(accounts)} accounts")
    else:
        logger.warning("no valid accounts found")
    
    return accounts


def save_results(results, filename='results.json'):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    logger.info(f"saved to {filename}")


def process_batch(accounts, delay=5):
    results = []
    
    logger.info(f"processing {len(accounts)} accounts")
    
    for idx, account in enumerate(accounts, 1):
        logger.info(f"[{idx}/{len(accounts)}] starting")
        
        cookie = account['cookie']
        password = account['password']
        
        result = {
            'account_number': idx,
            'cookie_preview': cookie[:20] + '...' if len(cookie) > 20 else cookie,
            'success': False,
            'error': None,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        }
        
        try:
            roblox = RobloxSession(cookie, password)
            success = roblox.set_birthdate()
            result['success'] = success
            
            if success:
                logger.success(f"[{idx}/{len(accounts)}] done")
            else:
                logger.error(f"[{idx}/{len(accounts)}] failed")
                result['error'] = 'process returned false'
                
        except Exception as e:
            logger.error(f"[{idx}/{len(accounts)}] error: {str(e)}")
            result['error'] = str(e)
        
        results.append(result)
        
        if idx < len(accounts) and delay > 0:
            logger.info(f"waiting {delay}s")
            time.sleep(delay)
    
    successful = sum(1 for r in results if r['success'])
    failed = len(results) - successful
    
    logger.info(f"results: {successful} successful, {failed} failed")
    
    if failed > 0:
        for r in results:
            if not r['success']:
                logger.warning(f"account {r['account_number']}: {r['error'] or 'unknown error'}")
    
    return results


def manual_mode():
    roblosecurity = get_input("cookie: ").strip()
    password = get_input("pw: ").strip()
    
    if not roblosecurity or not password:
        logger.error("cookie and pw required")
        return False
    
    roblox = RobloxSession(roblosecurity, password)
    success = roblox.set_birthdate()
    
    if success:
        logger.success("completed")
    else:
        logger.error("failed")
    
    return success


def auto_mode():
    console.print("[dim]format: user:pass:cookie (one per line)[/dim]\n")
    
    filename = get_input("file name: ").strip()
    
    if not filename:
        logger.error("name required")
        return
    
    accounts = load_accounts_from_file(filename)
    
    if not accounts:
        logger.error("no accounts loaded")
        return
    
    delay_input = get_input("delay between accounts: ").strip()
    delay = 5
    if delay_input:
        try:
            delay = int(delay_input)
        except ValueError:
            logger.warning("invalid, using default")
    
    confirm = get_input(f"{len(accounts)} accounts with {delay}s delay? (y/n): ").strip().lower()
    
    if confirm not in ['yes', 'y']:
        logger.info("cancelled")
        return
    
    results = process_batch(accounts, delay)
    save_results(results)


def main():
    console.print("[cyan1]1 |[/cyan1] manual")
    console.print("[cyan1]2 |[/cyan1] auto")
    choice = get_input("").strip()
    
    if choice == '1':
        manual_mode()
    elif choice == '2':
        auto_mode()
    else:
        logger.error("invalid")


if __name__ == "__main__":
    main()
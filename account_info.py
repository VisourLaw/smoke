from session_noproxy import Session
from util import Util
from datetime import datetime
import robloxpy

config = Util.get_config()
rare_items = config["rareItems"]

def make_str(l):
    if l:
        s = ", ".join(l)
        max_length = 1024
        return s[:max_length - 3] + "..." if len(s) > max_length else s
    else:
        return "None"

def format_number(num):
    if num is None:
        return "_unknown"
    try:
        return "{:,}".format(int(num))
    except (ValueError, TypeError):
        return "_unknown"

def retry(func):
    def wrapper(*func_args, **func_kwargs):
        attempt = 0
        while attempt < 3:
            try:
                return func(*func_args, **func_kwargs)
            except Exception as e:
                if hasattr(e, 'response') and e.response.status_code == 401:
                    return "Unauthorized"
                print(f"Error occurred: {e}")
                attempt += 1
                if attempt == 3:
                    raise
    return wrapper

@retry
def get_rap(session: Session, UserID: int) -> str:
    ErroredRAP = 0
    TotalValue = 0
    Cursor = ""
    Done = False
    while not Done:
        try:
            response = session.get(f"https://inventory.roblox.com/v1/users/{UserID}/assets/collectibles?sortOrder=Asc&limit=100&cursor={Cursor}")
            if response.status_code == 401:
                return "Unauthorized"
            Items = response.json()
            next_cursor = Items.get('nextPageCursor')
            if next_cursor == "null" or next_cursor is None:
                Done = True
            else:
                Cursor = next_cursor

            for Item in Items["data"]:
                try:
                    RAP = int(Item['recentAveragePrice'])
                    TotalValue += RAP
                except:
                    pass
        except Exception as ex:
            Done = True
            print(f"Error retrieving RAP: {ex}")
    return format_number(TotalValue)

@retry
def get_robux(session: Session, user_id):
    try:
        response = session.get(f"https://economy.roblox.com/v1/users/{user_id}/currency")
        if response.status_code == 401:
            return "_unknown"
        robux_value = response.json().get("robux")
        if robux_value is None:
            return "_unknown"
        return format_number(robux_value)
    except Exception as e:
        print(f"Error retrieving Robux: {e}")
        return "_unknown"

@retry
def is_premium(session: Session, user_id):
    try:
        response = session.get(f"https://premiumfeatures.roblox.com/v1/users/{user_id}/validate-membership")
        if response.status_code == 401:
            return "_unknown"
        return response.text == "true"
    except Exception as e:
        print(f"Error checking premium status: {e}")
        return "_unknown"

@retry
def get_pending_and_summary(session: Session, user_id):
    try:
        response = session.get(f"https://economy.roblox.com/v2/users/{user_id}/transaction-totals?timeFrame=Year&transactionType=summary")
        if response.status_code == 401:
            return ["_unknown", "_unknown"]
        data = response.json()
        pending = data.get("pendingRobuxTotal")
        incoming = data.get("incomingRobuxTotal")
        return [
            format_number(pending) if pending is not None else "_unknown",
            format_number(incoming) if incoming is not None else "_unknown"
        ]
    except Exception as e:
        print(f"Error retrieving pending and summary: {e}")
        return ["_unknown", "_unknown"]

@retry
def has_payment_info(session: Session) -> bool | str:
    try:
        response = session.get("https://apis.roblox.com/payments-gateway/v1/payment-profiles")
        if response.status_code == 401:
            return "_unknown"
        if response.status_code == 200 and len(response.json()) != 0:
            return True
        return False
    except Exception as e:
        print(f"Error checking payment info: {e}")
        return "_unknown"

@retry
def get_items(session: Session, user_id) -> dict[str, str]:
    items = {
        "rare_items": [],
        "hats": [],
        "faces": [],
        "heads": [],
        "limited_items": []
    }

    urls = {
        "hats": f"https://inventory.roblox.com/v2/users/{user_id}/inventory/8?cursor=&limit=100&sortOrder=Desc",
        "faces": f"https://inventory.roblox.com/v2/users/{user_id}/inventory/18?cursor=&limit=100&sortOrder=Desc",
        "heads": f"https://inventory.roblox.com/v2/users/{user_id}/inventory/17?cursor=&limit=100&sortOrder=Desc"
    }

    import time

    max_retries = 3
    retry_delay = 2

    try:
        limiteds, limited_ids = robloxpy.User.External.GetLimiteds(user_id)
        items["limited_items"] = limiteds
        for asset_name, asset_id in zip(limiteds, limited_ids):
            if str(asset_id) in rare_items: 
                items["rare_items"].append(asset_name)
    except Exception as e:
        print(f"Error retrieving limited items: {e}")

    for key, url in urls.items():
        for attempt in range(max_retries):
            try:
                response = session.get(url)
                if response.status_code == 401:
                    items[key] = ["Unauthorized"]
                    break
                if response.status_code == 200:
                    data = response.json().get("data", [])
                    for item in data:
                        asset_id = item.get("assetId")
                        asset_name = item.get("assetName")
                        items[key].append(asset_name)
                        if str(asset_id) in rare_items: 
                            items["rare_items"].append(asset_name)
                    break
                else:
                    print(f"Failed to retrieve {key}, status code: {response.status_code}")
            except Exception as e:
                print(f"Error retrieving {key} (attempt {attempt + 1}/{max_retries}): {e}")
            
            if attempt < max_retries - 1:
                time.sleep(retry_delay)

    return {
        "rare_items": make_str(items["rare_items"]),
        "hats": make_str(items["hats"]),
        "faces": make_str(items["faces"]),
        "heads": make_str(items["heads"]),
        "limited_items": make_str(items["limited_items"]),
        "is_verified": "Sign" if "Verified Sign" in items["hats"] else "Hat" if "Verified, Bonafide, Plaidafied" in items["hats"] else False,
        "total_items": len(items["hats"]) + len(items["limited_items"])
    }


@retry
def balance(session: Session):
    try:
        response = session.get("https://apis.roblox.com/credit-balance/v1/get-conversion-metadata")
        if response.status_code == 401:
            return "Unauthorized"
        if response.status_code == 200:
            data = response.json()
            credit_balance = data.get("creditBalance")
            if credit_balance is None:
                return "None"
            return format_number(credit_balance)
        else:
            return f"Failed to retrieve data: {response.status_code}"
    except Exception as e:
        print(f"Error retrieving balance: {e}")
        return "Failed to retrieve balance"

@retry
def get_creation_date(session: Session, user_id: int) -> str:
    try:
        response = session.get(f"https://users.roblox.com/v1/users/{user_id}")
        if response.status_code == 401:
            return "Unauthorized"
        user_data = response.json()
        creation_date = user_data.get("created")
        if not creation_date:
            return "_unknown"
    
        if '.' in creation_date and creation_date.count('.') == 1:
            base, fraction = creation_date.rsplit('.', 1)
            fraction = fraction.rstrip('Z')
            fraction = fraction.ljust(6, '0')
            fixed_date_str = f"{base}.{fraction}Z"
            parsed_date = datetime.fromisoformat(fixed_date_str.replace('Z', '+00:00'))
        else:
            parsed_date = datetime.fromisoformat(creation_date.replace('Z', '+00:00'))
        
        return str(parsed_date.year)
    except Exception as e:
        print(f"Error retrieving creation date: {e}")
        return "_unknown"

@retry
def get_thumbnail(session: Session, user_id: int) -> str:
    try:
        response = session.get(f"https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds={user_id}&size=420x420&format=Png&isCircular=false")
        if response.status_code == 401:
            return "Unauthorized"
        if response.status_code == 200:
            data = response.json().get("data")
            if data:
                image_url = data[0].get("imageUrl")
                if image_url != "":
                    return image_url
    except Exception as e:
        print(f"Error retrieving thumbnail for {user_id}: {e}")
        return "_unknown"
    return "_unknown"

@retry
def get_roblox_badges(session: Session, user_id: int) -> str:
    try:
        response = session.get(f"https://accountinformation.roblox.com/v1/users/{user_id}/roblox-badges")
        if response.status_code == 401:
            return "Unauthorized"
        if response.status_code == 200:
            data = response.json()
            badge_names = [item['name'] for item in data]
            return make_str(badge_names)
    except Exception as e:
        print(f"Error retrieving badges: {e}")
        return "_unknown"

@retry
def get_follower_count(user_id: int) -> str:
    try:
        followers = robloxpy.User.Friends.External.GetFollowerCount(user_id)
        return format_number(followers)
    except Exception as e:
        print(f"Error retrieving follower count: {e}")
        return "_unknown"

class AccountInfo:
    @staticmethod
    def get_account_info(session: Session, user_id) -> dict:
        try:
            robux = get_robux(session, user_id)
        except Exception as e:
            robux = "_unknown"
            print(f"Error in robux retrieval: {e}")

        try:
            payment_info = has_payment_info(session)
        except Exception as e:
            payment_info = "_unknown"
            print(f"Error in payment info retrieval: {e}")

        try:
            premium = is_premium(session, user_id)
        except Exception as e:
            premium = "_unknown"
            print(f"Error in premium status retrieval: {e}")

        try:
            rap = get_rap(session, user_id)
        except Exception as e:
            rap = "_unknown"
            print(f"Error in RAP retrieval: {e}")

        try:
            pending_and_summary = get_pending_and_summary(session, user_id)
            pending = pending_and_summary[0]
            summary = pending_and_summary[1]
        except Exception as e:
            pending = "_unknown"
            summary = "_unknown"
            print(f"Error in pending and summary retrieval: {e}")

        try:
            creation_date = get_creation_date(session, user_id)
        except Exception as e:
            creation_date = "_unknown"
            print(f"Error in creation date retrieval: {e}")

        try:
            user_balance = balance(session)
        except Exception as e:
            user_balance = "_unknown"
            print(f"Error in balance retrieval: {e}")

        try:
            followers = get_follower_count(user_id)
        except Exception as e:
            followers = "_unknown"
            print(f"Error in follower count retrieval: {e}")

        try:
            items = get_items(session, user_id)
        except Exception as e:
            items = {
                "rare_items": "_unknown",
                "hats": "_unknown",
                "faces": "_unknown",
                "heads": "_unknown",
                "limited_items": "_unknown",
                "is_verified": False,
                "total_items": "_unknown"
            }
            print(f"Error in items retrieval: {e}")

        try:
            image_url = get_thumbnail(session, user_id)
        except Exception as e:
            image_url = "_unknown"
            print(f"Error in thumbnail retrieval: {e}")

        try:
            badges = get_roblox_badges(session, user_id)
        except Exception as e:
            badges = "_unknown"
            print(f"Error in badges retrieval: {e}")

        return {
            "Robux": robux,
            "Balance": user_balance,
            "Premium": premium,
            "Payment Info": payment_info,
            "RAP": rap,
            "Pending": pending,
            "Summary": summary,
            "Creation Date": creation_date,
            "Hats": items["hats"],
            "Heads": items["heads"],
            "Faces": items["faces"],
            "Rare Items": items["rare_items"],
            "Limited Items": items["limited_items"],
            "Verified": items["is_verified"],
            "Total Items": format_number(items["total_items"]),
            "Badges": badges,
            "Thumbnail": image_url,
            "Followers": followers
        }
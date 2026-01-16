#!/usr/bin/env python3
import json
import os
import time
import argparse
import sys
import requests
from playwright.sync_api import sync_playwright
import re

# Defaults
DEFAULT_CONFIG_FILENAME = "yx_config.json"

def extract_workspace_id(url):
    match = re.search(r'workspaces/([a-zA-Z0-9]+)', url)
    if match:
        return match.group(1)
    return None

def load_config(config_path=None):
    # Priority:
    # 1. Explicit path (if provided)
    # 2. Local file (./yx_config.json)
    # 3. Home file (~/.yx_config.json)
    
    paths_to_check = []
    if config_path:
        paths_to_check.append(config_path)
    else:
        paths_to_check.append(os.path.join(os.getcwd(), DEFAULT_CONFIG_FILENAME))
        paths_to_check.append(os.path.join(os.path.expanduser("~"), f".{DEFAULT_CONFIG_FILENAME}"))
    
    target_path = None
    for p in paths_to_check:
        if os.path.exists(p):
            target_path = p
            break
            
    if not target_path:
        # If explicitly requested path missing, warn? simpler to just return empty
        return {}
        
    try:
        with open(target_path, 'r') as f:
            print(f"Loading config from: {target_path}")
            return json.load(f)
    except Exception as e:
        print(f"Error loading config {target_path}: {e}")
        return {}

# --- Crawling Logic ---

def get_nodes(workspace_id, parent_id, cookie_string):
    url = f"https://thoughts.aliyun.com/api/workspaces/{workspace_id}/nodes"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Cookie": cookie_string,
        "Referer": f"https://thoughts.aliyun.com/workspaces/{workspace_id}/overview"
    }
    params = {
        "pageSize": 500,
        "withDetail": "true"
    }
    if parent_id:
        params["_parentId"] = parent_id
        
    print(f"Fetching nodes for parent: {parent_id if parent_id else 'ROOT'}...")
    try:
        resp = requests.get(url, headers=headers, params=params)
        if resp.status_code == 200:
            return resp.json().get('result', [])
        else:
            print(f"Error fetching {parent_id}: {resp.status_code} {resp.text}")
            return []
    except Exception as e:
        print(f"Exception fetching {parent_id}: {e}")
        return []

def crawl_recursive(workspace_id, root_id, cookie_string, path_prefix=""):
    results = []
    nodes = get_nodes(workspace_id, root_id, cookie_string)
    
    for node in nodes:
        title = node.get('title', 'Untitled')
        node_type = node.get('type')
        node_id = node.get('_id')
        updated_at = node.get('updated') # Get timestamp
        current_path = os.path.join(path_prefix, title)
        
        item = {
            "id": node_id,
            "title": title,
            "type": node_type,
            "path": current_path,
            "updated": updated_at,
            "url": f"https://thoughts.aliyun.com/workspaces/{workspace_id}/docs/{node_id}" if node_type == 'document' else None
        }
        
        if node_type == 'document':
            print(f"Found Doc: {current_path} (Updated: {updated_at})")
            results.append(item)
        elif node_type == 'folder':
            print(f"Found Folder: {current_path}")
            # Recursively crawl
            children = crawl_recursive(workspace_id, node_id, cookie_string, current_path)
            results.extend(children)
            
    return results

def load_metadata(download_dir):
    path = os.path.join(download_dir, ".yx_metadata.json")
    if os.path.exists(path):
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_metadata(download_dir, metadata):
    path = os.path.join(download_dir, ".yx_metadata.json")
    try:
        with open(path, 'w') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
    except:
        pass

# --- Download Logic ---

def download_docs_from_list(docs, download_dir, cookie_string, sync_mode=False):
    os.makedirs(download_dir, exist_ok=True)
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        
        # Inject cookies
        if cookie_string:
            cookies = parse_cookies(cookie_string)
            context.add_cookies(cookies)
        else:
            print("Warning: No cookie provided. Access might fail.")
        
        page = context.new_page()
        
        print(f"Starting download of {len(docs)} documents to {download_dir}...")
        
        # Load metadata
        metadata = load_metadata(download_dir)
        total_docs = len(docs)
        
        for i, doc in enumerate(docs):
            title = doc.get('title', 'Untitled')
            url = doc.get('url')
            rel_path = doc.get('path', title)
            if not rel_path.endswith('.md'):
                rel_path += ".md"
            final_path = os.path.join(download_dir, rel_path)
            os.makedirs(os.path.dirname(final_path), exist_ok=True)
            
            if os.path.exists(final_path):
                if sync_mode:
                    doc_id = doc.get('id')
                    remote_updated = doc.get('updated')
                    local_info = metadata.get(doc_id, {})
                    local_updated = local_info.get('cloud_updated_at')
                    
                    # If we have local record and timestamp matches, skip
                    if local_updated and remote_updated and local_updated == remote_updated:
                        print(f"[{i+1}/{total_docs}] Skipping {rel_path} (No changes)")
                        continue
                    else:
                        print(f"[{i+1}/{total_docs}] Updating {rel_path} (Remote changed)")
                else:
                    print(f"[{i+1}/{total_docs}] Skipping {rel_path} (already exists)")
                    continue

            print(f"[{i+1}/{total_docs}] Processing: {rel_path}")
            
            if not url:
                 continue

            # Retry loop for flaky page/menu
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    page.goto(url)
                    try:
                        page.wait_for_load_state("networkidle", timeout=5000)
                    except:
                        pass
                    
                    # 1. Click "More" button
                    more_btn = None
                    strategies = [
                        '.tool-icon__305j.more__3hHl > .icon__3Axq',
                        "[class*='tool-icon'][class*='more']",
                        "[class*='more-icon']",
                        ".anticon-ellipsis"
                    ]
                    for sel in strategies:
                        try:
                            if page.locator(sel).first.is_visible():
                                 more_btn = page.locator(sel).first
                                 break
                        except:
                            pass
                    
                    if not more_btn:
                         try:
                             if page.get_by_label("更多").first.is_visible():
                                 more_btn = page.get_by_label("更多").first
                         except:
                             pass
                    
                    if not more_btn:
                         try:
                             page.locator(strategies[0]).first.wait_for(state="visible", timeout=3000)
                             more_btn = page.locator(strategies[0]).first
                         except:
                             pass

                    if more_btn:
                        more_btn.click()
                    else:
                        print(f"  Warning: 'More' button not found (Attempt {attempt+1}/{max_retries})")
                        if attempt < max_retries - 1:
                            continue
                        else:
                            break
                    
                    # 2. Interact with "Export as" & "Markdown"
                    export_found = False
                    try:
                        export_btn = page.locator("text=导出为")
                        # Wait for it to be visible after clicking More
                        try:
                            export_btn.wait_for(state="visible", timeout=2000)
                        except:
                            pass
                        
                        if export_btn.is_visible():
                            # STRATEGY 1: Hover and fast click
                            export_btn.hover(force=True)
                            time.sleep(0.5) 
                            
                            # Try to find Markdown option immediately
                            md_btn = page.locator("text=导出 Markdown").first
                            
                            # Attempt force click immediately even if not strictly visible yet
                            try:
                                 if md_btn.count() > 0:
                                     with page.expect_download(timeout=10000) as download_info:
                                         md_btn.click(force=True)
                                     
                                     download = download_info.value
                                     download.save_as(final_path)
                                     print(f"  Downloaded: {final_path}")
                                     export_found = True
                                 else:
                                     # STRATEGY 2: If not in DOM, maybe need to click Export As to generate submenu?
                                     export_btn.click(force=True)
                                     time.sleep(1)
                                     if md_btn.count() > 0:
                                         with page.expect_download(timeout=10000) as download_info:
                                             md_btn.click(force=True)
                                         download = download_info.value
                                         download.save_as(final_path)
                                         print(f"  Downloaded: {final_path}")
                                         export_found = True
                                     else:
                                         print(f"  Markdown option missing from DOM (Attempt {attempt+1}/{max_retries})")
                                         if attempt < max_retries - 1:
                                             # Force a retry
                                             raise Exception("Markdown option missing")
                                         
                            except Exception as dl_err:
                                if "Download event not caught" not in str(dl_err):
                                    print(f"  Download error: {dl_err}")
                                if attempt < max_retries - 1:
                                     raise dl_err
                        else:
                             print(f"  'Export as' not visible (Attempt {attempt+1}/{max_retries})")
                             if attempt < max_retries - 1:
                                 continue
                             
                    except Exception as ex:
                        if not export_found:
                             print(f"  Failed interacting with Menu: {ex}")
                             if attempt < max_retries - 1:
                                 print("  Retrying...")
                                 time.sleep(1)
                                 continue
                             else:
                                 break

                    if export_found:
                        # Update metadata
                        metadata[doc.get('id')] = {
                            "path": rel_path,
                            "cloud_updated_at": doc.get('updated'),
                            "downloaded_at": time.time()
                        }
                        save_metadata(download_dir, metadata)
                        
                        time.sleep(1)
                        break # Success, exit retry loop
                    
                    time.sleep(1)
                    
                except Exception as e:
                    print(f"  Error on attempt {attempt+1}: {e}")
                    if attempt == max_retries - 1:
                        print(f"  Failed to process {title} after {max_retries} attempts.")

        browser.close()

def parse_cookies(cookie_string):
    cookies = []
    for item in cookie_string.split(';'):
        if '=' in item:
            name, value = item.strip().split('=', 1)
            cookies.append({'name': name, 'value': value, 'domain': '.aliyun.com', 'path': '/'})
    return cookies


def get_workspace_info(workspace_id, cookie_string):
    url = f"https://thoughts.aliyun.com/api/workspaces/{workspace_id}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Cookie": cookie_string,
        "Referer": "https://thoughts.aliyun.com/"
    }
    try:
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            data = resp.json()
            # Workspaces API returns the object directly, not wrapped in 'result' like nodes API
            # But handle both just in case
            name = data.get('name')
            if not name:
                res = data.get('result', {})
                name = res.get('name') or res.get('title')
            
            return name or "aliyun_downloads"
        else:
            print(f"Warning: Could not fetch workspace info: {resp.status_code}")
            return "aliyun_downloads"
    except Exception as e:
        print(f"Warning: Failed to fetch workspace info: {e}")
        return "aliyun_downloads"

def sanitize_filename(name):
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()

def main():
    parser = argparse.ArgumentParser(description="Aliyun Knowledge Base Downloader (yx_downloader)")
    
    parser.add_argument("--url", "-u", required=True, help="Workspace Overview URL (e.g. https://thoughts.aliyun.com/workspaces/xxxx/overview)")
    parser.add_argument("--output", "-o", default=None, help="Directory to save files (defaults to workspace name)")
    parser.add_argument("--config", help=f"Path to config file (defaults to ./yx_config.json or ~/.yx_config.json)")
    parser.add_argument("--cookie", help="Cookie string (overrides config)")
    parser.add_argument("--sync", action="store_true", help="Enable synchronization mode (only download new/modified files)")
    
    args = parser.parse_args()
    
    # Load config
    config = load_config(args.config)
    cookie_str = args.cookie if args.cookie else config.get("cookie", "")
    if not cookie_str:
        cookie_str = os.environ.get("ALIYUN_COOKIE", "")
        
    if not cookie_str:
        print("Error: No cookie provided via --cookie, config file, or ALIYUN_COOKIE env var.")
        return

    workspace_id = extract_workspace_id(args.url)
    if not workspace_id:
        print("Error: Could not extract workspace ID from URL")
        return
    
    # Determine output directory
    output_dir = args.output
    if not output_dir:
        print("Fetching workspace info to determine output directory name...")
        ws_name = get_workspace_info(workspace_id, cookie_str)
        output_dir = sanitize_filename(ws_name)
        if not output_dir:
            output_dir = "aliyun_downloads"
    
    print(f"Download target directory: {output_dir}")
        
    print(f"Crawling workspace {workspace_id} for download...")
    docs = crawl_recursive(workspace_id, None, cookie_str)
    print(f"Found {len(docs)} documents.")
    
    download_docs_from_list(docs, output_dir, cookie_str, sync_mode=args.sync)

if __name__ == "__main__":
    main()

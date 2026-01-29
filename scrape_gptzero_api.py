#!/usr/bin/env python3
"""
Scrape GPTZero Citation Verification data using their API.
Extracts: verified/total counts, and details on failed citations.

No external dependencies - uses only Python standard library.
"""

import csv
import json
import re
import ssl
import time
from collections import Counter
from pathlib import Path
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError


# Disable SSL verification (needed for some systems)
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE


def extract_doc_id(url: str) -> str:
    """Extract document ID from GPTZero share URL."""
    match = re.search(r'/documents/([a-f0-9-]+)/share', url)
    return match.group(1) if match else None


def fetch_scan_data(doc_id: str) -> dict | None:
    """Fetch citation scan data from GPTZero API."""
    api_url = f"https://api.gptzero.me/v2/scan-history/{doc_id}"
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
        'Accept': 'application/json',
        'Origin': 'https://app.gptzero.me',
        'Referer': f'https://app.gptzero.me/documents/{doc_id}/share'
    }
    
    try:
        req = Request(api_url, headers=headers)
        with urlopen(req, timeout=30, context=SSL_CONTEXT) as response:
            return json.loads(response.read().decode('utf-8'))
    except HTTPError as e:
        print(f"    HTTP Error {e.code}: {e.reason}")
        return None
    except URLError as e:
        print(f"    URL Error: {e.reason}")
        return None
    except Exception as e:
        print(f"    Error: {e}")
        return None


def is_citation_verified(cite: dict) -> tuple:
    """
    Determine if a citation is verified using the EXACT UI logic.
    
    UI Logic (from GPTZero frontend):
    - status == 'not_exists' → error (NOT verified)
    - status == 'unsure' OR ai_scan.predicted_class == 'ai' → warning (NOT verified)
    - Otherwise → success (verified)
    
    Returns: (is_verified: bool, check_type: str)
    """
    ce = cite.get('citation_exists', {})
    ai_scan = cite.get('ai_scan', {})
    
    status = ce.get('status', 'unknown')
    ai_predicted = ai_scan.get('predicted_class') if ai_scan else None
    
    if status == 'not_exists':
        return False, 'error'
    elif status == 'unsure' or ai_predicted == 'ai':
        return False, 'warning'
    else:
        return True, 'success'


def parse_citation_data(api_response: dict) -> dict:
    """
    Parse the API response to extract citation verification stats.
    
    IMPORTANT: The API may return MULTIPLE ai_plagiarism_document entries
    (representing different scans). We use only the LATEST scan (by createdAt)
    to match the UI display exactly.
    
    UI Verification Logic:
    - status='not_exists' → NOT verified (error)
    - status='unsure' OR ai_scan.predicted_class='ai' → NOT verified (warning)
    - Otherwise → verified (success)
    
    Structure: data.ai_plagiarism_document[*].outputJson.bibliographic_citations[]
    """
    result = {
        "verified": 0,
        "total": 0,
        "unsure": 0,
        "not_exists": 0,
        "ai_flagged": 0,  # New: exists but flagged as AI-written
        "failed_citations": [],
        "paper_title": "",
    }
    
    if not api_response or 'data' not in api_response:
        return result
    
    data = api_response['data']
    result['paper_title'] = data.get('title', '')[:200]
    
    # Get all AI plagiarism documents
    ai_docs = data.get('ai_plagiarism_document', [])
    if not ai_docs:
        return result
    
    # Find the LATEST ai_plagiarism_document by createdAt
    # This matches what the UI displays
    latest_doc = max(ai_docs, key=lambda x: x.get('createdAt', ''))
    
    output_json = latest_doc.get('outputJson', {})
    if not output_json:
        return result
    
    bib_citations = output_json.get('bibliographic_citations', [])
    
    result['total'] = len(bib_citations)
    
    for cite in bib_citations:
        cite_text = cite.get('text', '').strip()
        if not cite_text:
            continue
        
        ce = cite.get('citation_exists', {})
        ai_scan = cite.get('ai_scan', {})
        status = ce.get('status', 'unknown')
        ai_predicted = ai_scan.get('predicted_class') if ai_scan else None
        
        # Use the exact UI logic
        is_verified, check_type = is_citation_verified(cite)
        
        if is_verified:
            result['verified'] += 1
        else:
            # Categorize the failure reason
            if status == 'not_exists':
                result['not_exists'] += 1
            elif status == 'unsure':
                result['unsure'] += 1
            elif ai_predicted == 'ai':
                result['ai_flagged'] += 1
            
            result['failed_citations'].append({
                'citation_text': cite_text,
                'status': status,
                'check_type': check_type,
                'ai_predicted': ai_predicted,
                'hallucination_label': ce.get('hallucination_label', ''),
                'reason': ce.get('justification', 'No reason given'),
                'score': ce.get('confidence_score', ce.get('score', 0)),
            })
    
    return result


def scrape_all_links(csv_path: str, output_prefix: str):
    """Read all links from CSV and fetch citation data from each via API."""
    
    # Read links from CSV
    links = []
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            links.append(row['gptzero_sources_url'])
    
    print(f"Found {len(links)} links to process")
    print("="*70)
    
    results = []
    
    for i, url in enumerate(links, 1):
        doc_id = extract_doc_id(url)
        if not doc_id:
            print(f"[{i:3}] Could not extract doc ID from: {url}")
            continue
        
        print(f"[{i:3}/{len(links)}] {doc_id[:8]}...", end=" ")
        
        api_data = fetch_scan_data(doc_id)
        citation_data = parse_citation_data(api_data)
        
        unverified = citation_data['total'] - citation_data['verified']
        
        result = {
            "index": i,
            "url": url,
            "doc_id": doc_id,
            "verified": citation_data['verified'],
            "total": citation_data['total'],
            "unverified": unverified,
            "unsure": citation_data['unsure'],
            "not_exists": citation_data['not_exists'],
            "ai_flagged": citation_data.get('ai_flagged', 0),
            "failed_citations": citation_data['failed_citations'],
            "paper_title": citation_data['paper_title'],
        }
        
        results.append(result)
        
        if unverified > 0:
            print(f"⚠️  {result['verified']}/{result['total']} verified ({unverified} issues)")
        else:
            print(f"✓ {result['verified']}/{result['total']} verified")
        
        # Be polite to the API
        time.sleep(0.3)
    
    # Save results
    save_results(results, output_prefix)
    
    return results


def save_results(results: list, output_prefix: str):
    """Save results to CSV and JSON files."""
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    # Save summary CSV
    csv_path = f"{output_prefix}_summary_{timestamp}.csv"
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['index', 'doc_id', 'paper_title', 'verified', 'total', 'unverified', 'unsure', 'not_exists', 'ai_flagged', 'url'])
        for r in results:
            writer.writerow([
                r['index'], 
                r['doc_id'], 
                r['paper_title'][:100].replace('\n', ' ') if r['paper_title'] else '',
                r['verified'], 
                r['total'], 
                r['unverified'],
                r['unsure'],
                r['not_exists'],
                r.get('ai_flagged', 0),
                r['url']
            ])
    
    print(f"\n✓ Saved summary to {csv_path}")
    
    # Save failed citations CSV
    failed_csv_path = f"{output_prefix}_failed_{timestamp}.csv"
    with open(failed_csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['doc_index', 'doc_id', 'status', 'hallucination_label', 'citation_text', 'reason'])
        for r in results:
            for fc in r['failed_citations']:
                writer.writerow([
                    r['index'],
                    r['doc_id'],
                    fc.get('status', ''),
                    fc.get('hallucination_label', ''),
                    fc.get('citation_text', '')[:300].replace('\n', ' '),
                    fc.get('reason', '')[:500].replace('\n', ' ')
                ])
    
    print(f"✓ Saved failed citations to {failed_csv_path}")
    
    # Save full JSON
    json_path = f"{output_prefix}_full_{timestamp}.json"
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    
    print(f"✓ Saved full results to {json_path}")
    
    # Print statistics
    print_statistics(results)


def print_statistics(results: list):
    """Print summary statistics."""
    
    total_verified = sum(r['verified'] for r in results)
    total_citations = sum(r['total'] for r in results)
    total_unverified = total_citations - total_verified
    total_unsure = sum(r['unsure'] for r in results)
    total_not_exists = sum(r['not_exists'] for r in results)
    total_ai_flagged = sum(r.get('ai_flagged', 0) for r in results)
    
    docs_with_issues = [r for r in results if r['unverified'] > 0]
    docs_with_hallucinations = [r for r in results if r['not_exists'] > 0]
    
    print("\n" + "="*70)
    print("📊 CITATION VERIFICATION STATISTICS (using exact UI logic)")
    print("="*70)
    print(f"Total documents scanned:      {len(results)}")
    print(f"Total citations analyzed:     {total_citations}")
    print(f"")
    print(f"✓ Verified:                   {total_verified} ({total_verified/total_citations*100:.1f}%)" if total_citations > 0 else "")
    print(f"⚠️  Unsure:                     {total_unsure}")
    print(f"🤖 AI-flagged (exists but AI): {total_ai_flagged}")
    print(f"❌ Not exists (hallucinated):  {total_not_exists}")
    print()
    print(f"Documents with issues:        {len(docs_with_issues)}")
    print(f"Documents with hallucinations: {len(docs_with_hallucinations)}")
    print()
    
    if docs_with_issues:
        print("📋 Documents with citation issues (sorted by # issues):")
        print("-"*70)
        for r in sorted(docs_with_issues, key=lambda x: x['unverified'], reverse=True)[:25]:
            title = r['paper_title'][:45].replace('\n', ' ') + "..." if len(r.get('paper_title', '')) > 45 else r.get('paper_title', 'Unknown').replace('\n', ' ')
            issues = []
            if r['not_exists'] > 0:
                issues.append(f"{r['not_exists']}❌")
            if r['unsure'] > 0:
                issues.append(f"{r['unsure']}⚠️")
            if r.get('ai_flagged', 0) > 0:
                issues.append(f"{r['ai_flagged']}🤖")
            issue_str = " ".join(issues)
            print(f"  [{r['index']:3}] {r['verified']:2}/{r['total']:2} verified | {issue_str:10} | {title}")
    
    # Print all hallucinated citations
    print()
    print("="*70)
    print("❌ ALL HALLUCINATED CITATIONS (status='not_exists'):")
    print("="*70)
    for r in results:
        for fc in r['failed_citations']:
            if fc['status'] == 'not_exists':
                print(f"\nDoc [{r['index']}]: {r['paper_title'][:50].replace(chr(10), ' ')}...")
                print(f"Citation: {fc['citation_text'][:200]}...")
                print(f"Reason: {fc['reason'][:200]}...")


def main():
    csv_path = "gptzero_sources_links.csv"
    output_prefix = "gptzero_citations"
    
    if not Path(csv_path).exists():
        print(f"Error: {csv_path} not found!")
        print("Please run the link extraction script first.")
        return
    
    results = scrape_all_links(csv_path, output_prefix)


if __name__ == "__main__":
    main()

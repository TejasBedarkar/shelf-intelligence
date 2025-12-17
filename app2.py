# # app.py - Production Retail Shelf Intelligence API
# from flask import Flask, request, jsonify, send_file
# from flask_cors import CORS
# import base64
# import os
# import json
# import re
# import hashlib
# from datetime import datetime
# from typing import Dict, Optional
# from openai import OpenAI
# import mimetypes
# import csv
# import logging
# from logging.handlers import RotatingFileHandler
# from io import StringIO

# # ------------------ PRODUCTION CONFIGURATION ------------------
# app = Flask(__name__)

# # Security & Performance Configuration
# app.config.update(
#     # Security
#     SECRET_KEY=os.environ.get('SECRET_KEY', os.urandom(24)),
#     SESSION_COOKIE_SECURE=True,
#     SESSION_COOKIE_HTTPONLY=True,
#     REMEMBER_COOKIE_SECURE=True,
#     REMEMBER_COOKIE_HTTPONLY=True,
    
#     # Performance
#     MAX_CONTENT_LENGTH=16 * 1024 * 1024,  # 16MB max file size
#     JSON_SORT_KEYS=False,
    
#     # Application
#     PREFERRED_URL_SCHEME='https',
#     DEBUG=False
# )

# # Enable CORS with production settings
# CORS(app, resources={
#     r"/api/*": {
#         "origins": os.environ.get('ALLOWED_ORIGINS', '*').split(','),
#         "methods": ["GET", "POST", "OPTIONS"],
#         "allow_headers": ["Content-Type", "Authorization"],
#         "max_age": 3600
#     }
# })

# # ------------------ PRODUCTION LOGGING ------------------
# def setup_logging():
#     """Configure production logging"""
#     if not os.path.exists('logs'):
#         os.mkdir('logs')
    
#     file_handler = RotatingFileHandler(
#         'logs/shelf_api.log',
#         maxBytes=10240,
#         backupCount=10
#     )
#     file_handler.setFormatter(logging.Formatter(
#         '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
#     ))
#     file_handler.setLevel(logging.INFO)
#     app.logger.addHandler(file_handler)
#     app.logger.setLevel(logging.INFO)
#     app.logger.info('Shelf Intelligence API startup')

# setup_logging()

# # ------------------ GLOBAL INSTANCES ------------------
# # Initialize OpenAI client with error handling
# try:
#     client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
#     if not client.api_key:
#         app.logger.error('OPENAI_API_KEY not found in environment variables')
#         raise ValueError('OPENAI_API_KEY is required')
# except Exception as e:
#     app.logger.error(f'Failed to initialize OpenAI client: {str(e)}')
#     client = None

# # In-memory cache with size limit (use Redis in production)
# MAX_CACHE_SIZE = 100
# image_cache = {}
# analysis_history = []

# # ------------------ UTILITY FUNCTIONS ------------------
# def encode_image(file_bytes: bytes, filename: str) -> str:
#     """Encode image to base64 with proper mime type"""
#     try:
#         mime_type = mimetypes.guess_type(filename)[0] or 'image/jpeg'
#         base64_str = base64.b64encode(file_bytes).decode('utf-8')
#         return f"data:{mime_type};base64,{base64_str}"
#     except Exception as e:
#         app.logger.error(f'Image encoding error: {str(e)}')
#         raise

# def get_image_hash(file_bytes: bytes) -> str:
#     """Generate unique hash for image caching"""
#     return hashlib.sha256(file_bytes).hexdigest()

# def create_product_hierarchy(products: Dict) -> Dict:
#     """Create hierarchical product categorization"""
#     categories = {
#         'Beverages': ['coke', 'pepsi', 'sprite', 'water', 'juice', 'soda', 'drink', 'cola', 'fanta'],
#         'Snacks': ['chips', 'cookies', 'biscuits', 'snack', 'nuts', 'chocolate', 'candy', 'wafers'],
#         'Canned Goods': ['can', 'tin', 'beans', 'corn', 'tuna', 'soup', 'vegetables'],
#         'Dairy': ['milk', 'cheese', 'yogurt', 'butter', 'cream', 'curd'],
#         'Household': ['cleaner', 'soap', 'detergent', 'tissue', 'paper', 'shampoo', 'conditioner'],
#         'Personal Care': ['toothpaste', 'deodorant', 'soap', 'shaving', 'cream', 'lotion'],
#         'Other': []
#     }
    
#     categorized = {cat: {} for cat in categories.keys()}
    
#     for product, count in products.items():
#         product_lower = product.lower()
#         categorized_found = False
        
#         for category, keywords in categories.items():
#             if category == 'Other':
#                 continue
#             if any(keyword in product_lower for keyword in keywords):
#                 categorized[category][product] = count
#                 categorized_found = True
#                 break
        
#         if not categorized_found:
#             categorized['Other'][product] = count
    
#     return {k: v for k, v in categorized.items() if v}

# def get_analysis_prompt(context: str = "general") -> str:
#     """Get appropriate prompt based on context"""
#     base_prompt = """You are a world-class retail shelf analysis expert.

# CRITICAL INSTRUCTIONS:
# 1. COUNT EVERY VISIBLE ITEM
# 2. BE SPECIFIC WITH NAMES
# 3. DIFFERENTIATE VARIETIES
# 4. BE THOROUGH

# OUTPUT REQUIREMENTS:
# - Respond ONLY with valid JSON
# - No markdown, no explanations
# - All counts must be integers >= 0
# """
    
#     return base_prompt + """

# JSON OUTPUT FORMAT:
# {
#   "total_products": integer,
#   "products": {
#     "exact_product_name_1": count
#   },
#   "empty_space_percentage": "XX%",
#   "shelf_health": "Excellent|Good|Moderate|Poor|Critical",
#   "restock_priority": "Low|Medium|High|Urgent",
#   "retail_insights": ["insight 1", "insight 2", "insight 3"]
# }
# """

# def extract_json_from_response(response_text: str) -> Optional[Dict]:
#     """Robust JSON extraction from model response"""
#     try:
#         text = response_text.strip()
        
#         if text.startswith("```json"):
#             text = text[7:-3].strip()
#         elif text.startswith("```"):
#             text = text[3:-3].strip()
        
#         json_match = re.search(r'\{.*\}', text, re.DOTALL)
#         if not json_match:
#             return None
        
#         json_str = json_match.group()
#         data = json.loads(json_str)
        
#         required_fields = ['total_products', 'products', 'empty_space_percentage', 
#                           'shelf_health', 'restock_priority', 'retail_insights']
        
#         for field in required_fields:
#             if field not in data:
#                 if field == 'total_products':
#                     data[field] = 0
#                 elif field == 'products':
#                     data[field] = {}
#                 elif field == 'retail_insights':
#                     data[field] = []
#                 else:
#                     data[field] = ""
        
#         return data
        
#     except json.JSONDecodeError as e:
#         app.logger.error(f'JSON parsing error: {str(e)}')
#         return None
#     except Exception as e:
#         app.logger.error(f'Unexpected error extracting JSON: {str(e)}')
#         return None

# def analyze_shelf_image(base64_image: str, shelf_context: str = "general") -> Optional[Dict]:
#     """Main analysis function with OpenAI"""
    
#     if not client:
#         app.logger.error('OpenAI client not initialized')
#         return None
    
#     try:
#         messages = [
#             {
#                 "role": "system",
#                 "content": "You are a precise retail analysis AI. You ONLY output valid JSON."
#             },
#             {
#                 "role": "user",
#                 "content": [
#                     {"type": "text", "text": get_analysis_prompt(shelf_context)},
#                     {
#                         "type": "image_url",
#                         "image_url": {
#                             "url": base64_image,
#                             "detail": "high"
#                         }
#                     }
#                 ]
#             }
#         ]
        
#         response = client.chat.completions.create(
#             model=os.environ.get('OPENAI_MODEL', 'gpt-4o'),
#             messages=messages,
#             temperature=0.1,
#             max_tokens=1500,
#             response_format={"type": "json_object"}
#         )
        
#         raw_output = response.choices[0].message.content
#         data = extract_json_from_response(raw_output)
        
#         if data and 'products' in data:
#             data['product_hierarchy'] = create_product_hierarchy(data['products'])
#             total = data.get('total_products', 0)
#             unique_products = len(data['products'])
#             data['unique_products'] = unique_products
            
#             if unique_products > 0:
#                 data['avg_per_product'] = total / unique_products
            
#             data['sorted_products'] = sorted(
#                 data['products'].items(), 
#                 key=lambda x: x[1], 
#                 reverse=True
#             )
        
#         return data
            
#     except Exception as e:
#         app.logger.error(f'Analysis failed: {str(e)}')
#         return None

# # ------------------ API ENDPOINTS ------------------
# @app.route('/api/health', methods=['GET'])
# def health_check():
#     """Health check endpoint"""
#     status = {
#         'status': 'healthy',
#         'service': 'Retail Shelf Intelligence API',
#         'version': '2.2',
#         'timestamp': datetime.now().isoformat(),
#         'openai_status': 'connected' if client else 'disconnected',
#         'cache_size': len(image_cache),
#         'history_size': len(analysis_history)
#     }
#     return jsonify(status)

# @app.route('/api/analyze', methods=['POST'])
# def analyze_image():
#     """Main endpoint for shelf image analysis"""
#     app.logger.info('Analysis request received')
    
#     try:
#         if 'image' not in request.files and 'base64_image' not in request.form:
#             app.logger.warning('No image provided in request')
#             return jsonify({
#                 'success': False,
#                 'error': 'No image provided',
#                 'message': 'Please provide an image file or base64 encoded image'
#             }), 400
        
#         shelf_context = request.form.get('shelf_context', 'general')
#         use_cache = request.form.get('use_cache', 'true').lower() == 'true'
        
#         image_hash = None
#         base64_image = None
        
#         if use_cache and 'image_hash' in request.form:
#             image_hash = request.form['image_hash']
#             if image_hash in image_cache:
#                 app.logger.info(f'Serving cached analysis for hash: {image_hash[:8]}')
#                 return jsonify({
#                     'success': True,
#                     'cached': True,
#                     'image_hash': image_hash,
#                     'data': image_cache[image_hash],
#                     'timestamp': datetime.now().isoformat()
#                 })
        
#         if 'image' in request.files:
#             file = request.files['image']
#             if file.filename == '':
#                 return jsonify({'error': 'No selected file'}), 400
            
#             file_bytes = file.read()
#             image_hash = get_image_hash(file_bytes)
#             base64_image = encode_image(file_bytes, file.filename)
#             app.logger.info(f'Processing file upload: {file.filename}')
        
#         elif 'base64_image' in request.form:
#             base64_image = request.form['base64_image']
            
#             if 'image_hash' in request.form:
#                 image_hash = request.form['image_hash']
#             else:
#                 try:
#                     if base64_image.startswith('data:'):
#                         base64_data = base64_image.split(',')[1]
#                     else:
#                         base64_data = base64_image
                    
#                     image_bytes = base64.b64decode(base64_data)
#                     image_hash = get_image_hash(image_bytes)
#                 except Exception as e:
#                     app.logger.warning(f'Hash generation failed, using fallback: {str(e)}')
#                     image_hash = hashlib.md5(base64_image.encode()).hexdigest()
            
#             app.logger.info('Processing base64 image upload')
        
#         if base64_image:
#             app.logger.info(f'Starting analysis with context: {shelf_context}')
#             data = analyze_shelf_image(base64_image, shelf_context)
            
#             if data:
#                 if image_hash:
#                     if len(image_cache) >= MAX_CACHE_SIZE:
#                         oldest_key = next(iter(image_cache))
#                         del image_cache[oldest_key]
#                         app.logger.info('Cache full, removed oldest entry')
                    
#                     image_cache[image_hash] = data
                    
#                     analysis_history.append({
#                         'timestamp': datetime.now().isoformat(),
#                         'image_hash': image_hash,
#                         'data_summary': {
#                             'total_products': data.get('total_products', 0),
#                             'shelf_health': data.get('shelf_health', 'Unknown'),
#                             'restock_priority': data.get('restock_priority', 'Medium')
#                         }
#                     })
                    
#                     if len(analysis_history) > 100:
#                         analysis_history.pop(0)
                
#                 app.logger.info(f'Analysis completed successfully. Products found: {data.get("total_products", 0)}')
#                 return jsonify({
#                     'success': True,
#                     'cached': False,
#                     'image_hash': image_hash,
#                     'data': data,
#                     'timestamp': datetime.now().isoformat()
#                 })
#             else:
#                 app.logger.error('Analysis returned no data')
#                 return jsonify({
#                     'success': False,
#                     'error': 'Analysis failed',
#                     'message': 'Could not analyze the image. Please try again with a clearer image.'
#                 }), 500
#         else:
#             return jsonify({
#                 'success': False,
#                 'error': 'Invalid image data'
#             }), 400
            
#     except Exception as e:
#         app.logger.error(f'API error in /analyze: {str(e)}', exc_info=True)
#         return jsonify({
#             'success': False,
#             'error': 'Internal server error',
#             'message': 'An unexpected error occurred. Please try again later.'
#         }), 500

# @app.route('/api/analysis/<image_hash>', methods=['GET'])
# def get_cached_analysis(image_hash):
#     """Retrieve cached analysis by hash"""
#     if image_hash in image_cache:
#         return jsonify({
#             'success': True,
#             'image_hash': image_hash,
#             'data': image_cache[image_hash],
#             'cached': True
#         })
#     else:
#         return jsonify({
#             'success': False,
#             'error': 'Analysis not found',
#             'message': 'No cached analysis found for this image hash'
#         }), 404

# @app.route('/api/export/json/<image_hash>', methods=['GET'])
# def export_json(image_hash):
#     """Export analysis as JSON"""
#     if image_hash in image_cache:
#         data = image_cache[image_hash]
#         response = jsonify(data)
#         response.headers['Content-Disposition'] = f'attachment; filename=shelf_analysis_{image_hash[:8]}.json'
#         return response
#     else:
#         return jsonify({
#             'success': False,
#             'error': 'Analysis not found'
#         }), 404

# @app.route('/api/export/csv/<image_hash>', methods=['GET'])
# def export_csv(image_hash):
#     """Export products as CSV"""
#     if image_hash in image_cache:
#         data = image_cache[image_hash]
#         products = data.get('products', {})
        
#         output = StringIO()
#         writer = csv.writer(output)
        
#         writer.writerow(['Product', 'Count', 'Percentage'])
        
#         total = data.get('total_products', 0)
#         for product, count in products.items():
#             percentage = (count / total * 100) if total > 0 else 0
#             writer.writerow([product, count, f"{percentage:.2f}%"])
        
#         csv_str = output.getvalue()
        
#         response = app.response_class(
#             response=csv_str,
#             status=200,
#             mimetype='text/csv',
#             headers={'Content-Disposition': f'attachment; filename=products_{image_hash[:8]}.csv'}
#         )
#         return response
#     else:
#         return jsonify({
#             'success': False,
#             'error': 'Analysis not found'
#         }), 404

# @app.route('/api/history', methods=['GET'])
# def get_history():
#     """Get analysis history"""
#     limit = min(int(request.args.get('limit', 10)), 100)  # Max 100 entries
#     recent_history = list(reversed(analysis_history[-limit:]))
    
#     return jsonify({
#         'success': True,
#         'count': len(recent_history),
#         'history': recent_history
#     })

# @app.route('/api/settings', methods=['GET'])
# def get_settings():
#     """Get available settings and configurations"""
#     return jsonify({
#         'success': True,
#         'settings': {
#             'supported_contexts': ['general', 'grocery', 'pharmacy', 'electronics', 'clothing'],
#             'supported_formats': ['jpg', 'jpeg', 'png', 'webp'],
#             'max_file_size_mb': 16,
#             'cache_enabled': True,
#             'cache_size': len(image_cache),
#             'max_cache_entries': MAX_CACHE_SIZE,
#             'history_size': len(analysis_history),
#             'openai_model': os.environ.get('OPENAI_MODEL', 'gpt-4o'),
#             'api_version': '2.2'
#         }
#     })

# @app.route('/api/clear_cache', methods=['POST'])
# def clear_cache():
#     """Clear all cached data (admin endpoint)"""
#     global image_cache, analysis_history
    
#     api_key = request.headers.get('X-API-Key')
#     expected_key = os.environ.get('ADMIN_API_KEY')
    
#     if not expected_key or api_key != expected_key:
#         return jsonify({
#             'success': False,
#             'error': 'Unauthorized'
#         }), 401
    
#     cache_count = len(image_cache)
#     history_count = len(analysis_history)
    
#     image_cache.clear()
#     analysis_history.clear()
    
#     app.logger.info(f'Cache cleared by admin. Removed {cache_count} cache entries and {history_count} history entries.')
    
#     return jsonify({
#         'success': True,
#         'message': f'Cache cleared. Removed {cache_count} entries from cache and {history_count} from history.',
#         'cache_size': 0,
#         'history_size': 0
#     })

# # ------------------ ERROR HANDLERS ------------------
# @app.errorhandler(404)
# def not_found(error):
#     return jsonify({
#         'success': False,
#         'error': 'Not found',
#         'message': 'The requested endpoint does not exist'
#     }), 404

# @app.errorhandler(405)
# def method_not_allowed(error):
#     return jsonify({
#         'success': False,
#         'error': 'Method not allowed',
#         'message': 'The HTTP method is not supported for this endpoint'
#     }), 405

# @app.errorhandler(413)
# def request_too_large(error):
#     return jsonify({
#         'success': False,
#         'error': 'File too large',
#         'message': f'File size exceeds limit of {app.config["MAX_CONTENT_LENGTH"] / (1024*1024)}MB'
#     }), 413

# @app.errorhandler(500)
# def internal_error(error):
#     app.logger.error(f'Internal server error: {str(error)}')
#     return jsonify({
#         'success': False,
#         'error': 'Internal server error',
#         'message': 'An unexpected error occurred. Please try again later.'
#     }), 500

# # ------------------ APPLICATION ENTRY POINT ------------------
# # This is for development only. In production, use Gunicorn/Waitress
# if __name__ == '__main__':
#     port = int(os.environ.get('PORT', 5000))
#     # DO NOT use debug=True in production
#     app.run(host='0.0.0.0', port=port, debug=False)


# app.py - User-Friendly Retail Shelf Intelligence API
from flask import Flask, request, jsonify
from flask_cors import CORS
import base64
import os
import json
import re
import hashlib
from datetime import datetime
from typing import Dict, Optional
from openai import OpenAI
import mimetypes
import logging
from logging.handlers import RotatingFileHandler
from functools import wraps

# ------------------ CONFIGURATION ------------------
app = Flask(__name__)

app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY', os.urandom(24)),
    MAX_CONTENT_LENGTH=16 * 1024 * 1024,  # 16MB
    JSON_SORT_KEYS=False,
    DEBUG=False
)

CORS(app, resources={
    r"/api/*": {
        "origins": os.environ.get('ALLOWED_ORIGINS', '*').split(','),
        "methods": ["GET", "POST", "OPTIONS"],
        "allow_headers": ["Content-Type"],
        "max_age": 3600
    }
})

# ------------------ LOGGING ------------------
def setup_logging():
    if not os.path.exists('logs'):
        os.mkdir('logs')
    
    file_handler = RotatingFileHandler('logs/shelf_api.log', maxBytes=10240, backupCount=10)
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s'
    ))
    file_handler.setLevel(logging.INFO)
    app.logger.addHandler(file_handler)
    app.logger.setLevel(logging.INFO)
    app.logger.info('Shelf Intelligence API startup')

setup_logging()

# ------------------ INITIALIZATION ------------------
try:
    client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
    if not client.api_key:
        raise ValueError('OPENAI_API_KEY is required')
except Exception as e:
    app.logger.error(f'OpenAI initialization failed: {str(e)}')
    client = None

MAX_CACHE_SIZE = 100
image_cache = {}

# ------------------ UTILITY FUNCTIONS ------------------
def encode_image(file_bytes: bytes, filename: str) -> str:
    """Convert image bytes to base64 for OpenAI"""
    mime_type = mimetypes.guess_type(filename)[0] or 'image/jpeg'
    base64_str = base64.b64encode(file_bytes).decode('utf-8')
    return f"data:{mime_type};base64,{base64_str}"

def get_image_hash(file_bytes: bytes) -> str:
    """Generate unique hash for caching"""
    return hashlib.sha256(file_bytes).hexdigest()

def create_product_hierarchy(products: Dict) -> Dict:
    """Organize products by category"""
    categories = {
        'Beverages': ['coke', 'pepsi', 'sprite', 'water', 'juice', 'soda', 'drink', 'cola', 'fanta'],
        'Snacks': ['chips', 'cookies', 'biscuits', 'snack', 'nuts', 'chocolate', 'candy', 'wafers'],
        'Canned Goods': ['can', 'tin', 'beans', 'corn', 'tuna', 'soup', 'vegetables'],
        'Dairy': ['milk', 'cheese', 'yogurt', 'butter', 'cream', 'curd'],
        'Household': ['cleaner', 'soap', 'detergent', 'tissue', 'paper', 'shampoo', 'conditioner'],
        'Personal Care': ['toothpaste', 'deodorant', 'soap', 'shaving', 'cream', 'lotion'],
        'Other': []
    }
    
    categorized = {cat: {} for cat in categories.keys()}
    
    for product, count in products.items():
        product_lower = product.lower()
        found = False
        
        for category, keywords in categories.items():
            if category == 'Other':
                continue
            if any(keyword in product_lower for keyword in keywords):
                categorized[category][product] = count
                found = True
                break
        
        if not found:
            categorized['Other'][product] = count
    
    return {k: v for k, v in categorized.items() if v}

def get_analysis_prompt() -> str:
    """Prompt for OpenAI vision model"""
    return """You are a retail shelf analysis expert. Analyze this shelf image carefully.

INSTRUCTIONS:
1. Count every visible product
2. Use specific product names (brand + size if visible)
3. Differentiate between product varieties
4. Estimate empty space percentage
5. Assess shelf condition

OUTPUT REQUIREMENTS - Respond ONLY with valid JSON:
{
  "total_products": <integer>,
  "products": {
    "Product Name 1": <count>,
    "Product Name 2": <count>
  },
  "empty_space_percentage": "XX%",
  "shelf_health": "Excellent|Good|Moderate|Poor|Critical",
  "restock_priority": "Low|Medium|High|Urgent",
  "retail_insights": [
    "Insight 1",
    "Insight 2",
    "Insight 3"
  ]
}"""

def extract_json_from_response(response_text: str) -> Optional[Dict]:
    """Extract and validate JSON from model response"""
    try:
        text = response_text.strip()
        
        # Remove markdown code blocks
        if text.startswith("```json"):
            text = text[7:-3].strip()
        elif text.startswith("```"):
            text = text[3:-3].strip()
        
        # Extract JSON object
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        if not json_match:
            return None
        
        data = json.loads(json_match.group())
        
        # Validate required fields
        required = ['total_products', 'products', 'empty_space_percentage', 
                   'shelf_health', 'restock_priority', 'retail_insights']
        
        for field in required:
            if field not in data:
                data[field] = 0 if field == 'total_products' else (
                    {} if field == 'products' else (
                        [] if field == 'retail_insights' else ""
                    )
                )
        
        return data
        
    except Exception as e:
        app.logger.error(f'JSON extraction error: {str(e)}')
        return None

def analyze_shelf_image(base64_image: str) -> Optional[Dict]:
    """Analyze shelf image using OpenAI Vision"""
    if not client:
        app.logger.error('OpenAI client not initialized')
        return None
    
    try:
        response = client.chat.completions.create(
            model=os.environ.get('OPENAI_MODEL', 'gpt-4o'),
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise retail analysis AI. Output only valid JSON."
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": get_analysis_prompt()},
                        {
                            "type": "image_url",
                            "image_url": {"url": base64_image, "detail": "high"}
                        }
                    ]
                }
            ],
            temperature=0.1,
            max_tokens=1500,
            response_format={"type": "json_object"}
        )
        
        data = extract_json_from_response(response.choices[0].message.content)
        
        if data and 'products' in data:
            # Add calculated fields
            data['product_hierarchy'] = create_product_hierarchy(data['products'])
            data['unique_products'] = len(data['products'])
            
            total = data.get('total_products', 0)
            if data['unique_products'] > 0:
                data['avg_per_product'] = round(total / data['unique_products'], 2)
            
            data['sorted_products'] = sorted(
                data['products'].items(), 
                key=lambda x: x[1], 
                reverse=True
            )
        
        return data
            
    except Exception as e:
        app.logger.error(f'Analysis failed: {str(e)}')
        return None

def manage_cache(image_hash: str, data: Dict):
    """Manage cache with size limits"""
    if len(image_cache) >= MAX_CACHE_SIZE:
        oldest = next(iter(image_cache))
        del image_cache[oldest]
    
    image_cache[image_hash] = {
        'data': data,
        'timestamp': datetime.now().isoformat()
    }

# ------------------ API ENDPOINT ------------------

@app.route('/api/analyze', methods=['POST'])
def analyze_image():
    """
    Analyze shelf image - Simple file upload
    
    Request: multipart/form-data with 'image' file
    Response: JSON with analysis results
    """
    app.logger.info('Analysis request received')
    
    try:
        # Validate image file
        if 'image' not in request.files:
            return jsonify({
                'success': False,
                'error': 'No image file provided',
                'message': 'Please upload an image file'
            }), 400
        
        file = request.files['image']
        
        if file.filename == '':
            return jsonify({
                'success': False,
                'error': 'No file selected',
                'message': 'Please select an image file'
            }), 400
        
        # Validate file type
        allowed_extensions = {'jpg', 'jpeg', 'png', 'webp'}
        file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        
        if file_ext not in allowed_extensions:
            return jsonify({
                'success': False,
                'error': 'Invalid file type',
                'message': f'Supported formats: {", ".join(allowed_extensions)}'
            }), 400
        
        # Read and hash image
        file_bytes = file.read()
        image_hash = get_image_hash(file_bytes)
        
        # Check cache
        if image_hash in image_cache:
            cached = image_cache[image_hash]
            app.logger.info(f'Cache hit: {image_hash[:8]}')
            return jsonify({
                'success': True,
                'cached': True,
                'image_hash': image_hash,
                'data': cached['data'],
                'cached_at': cached['timestamp'],
                'timestamp': datetime.now().isoformat()
            })
        
        # Convert to base64 for OpenAI
        base64_image = encode_image(file_bytes, file.filename)
        
        # Analyze image
        app.logger.info(f'Analyzing image: {file.filename}')
        data = analyze_shelf_image(base64_image)
        
        if data:
            # Cache result
            manage_cache(image_hash, data)
            
            app.logger.info(f'Analysis complete: {data.get("total_products", 0)} products found')
            return jsonify({
                'success': True,
                'cached': False,
                'image_hash': image_hash,
                'data': data,
                'timestamp': datetime.now().isoformat()
            })
        else:
            return jsonify({
                'success': False,
                'error': 'Analysis failed',
                'message': 'Unable to analyze image. Please try a clearer photo.'
            }), 500
            
    except Exception as e:
        app.logger.error(f'Error: {str(e)}', exc_info=True)
        return jsonify({
            'success': False,
            'error': 'Server error',
            'message': 'An unexpected error occurred'
        }), 500

# ------------------ ERROR HANDLERS ------------------

@app.errorhandler(404)
def not_found(error):
    return jsonify({
        'success': False,
        'error': 'Endpoint not found'
    }), 404

@app.errorhandler(405)
def method_not_allowed(error):
    return jsonify({
        'success': False,
        'error': 'Method not allowed'
    }), 405

@app.errorhandler(413)
def request_too_large(error):
    return jsonify({
        'success': False,
        'error': 'File too large',
        'message': 'Maximum file size is 16MB'
    }), 413

@app.errorhandler(500)
def internal_error(error):
    app.logger.error(f'Internal error: {str(error)}')
    return jsonify({
        'success': False,
        'error': 'Internal server error'
    }), 500

# ------------------ MAIN ------------------

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
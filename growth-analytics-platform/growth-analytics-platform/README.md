# Growth Analytics Platform

A high-performance, scalable backend system for real-time user analytics, A/B testing, and growth experimentation. Built to handle millions of events per day with sub-100ms latency.

![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-green.svg)
![Redis](https://img.shields.io/badge/Redis-7.0+-red.svg)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15+-blue.svg)
![License](https://img.shields.io/badge/License-MIT-yellow.svg)

## 🎯 Overview

This platform provides the backend infrastructure for growth engineering teams to:

- **Track user events** in real-time with high throughput
- **Run A/B experiments** with statistical significance calculations
- **Analyze conversion funnels** to identify drop-off points
- **Segment users** based on behavior and attributes
- **Feature flagging** for gradual rollouts and instant kill switches

## 🏗️ Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Client Apps   │────▶│   API Gateway   │────▶│  Event Ingestion│
│  (Web/iOS/Android)    │   (FastAPI)     │     │    Service      │
└─────────────────┘     └─────────────────┘     └────────┬────────┘
                                                         │
                        ┌────────────────────────────────┼────────────────────────────────┐
                        │                                │                                │
                        ▼                                ▼                                ▼
               ┌─────────────────┐            ┌─────────────────┐            ┌─────────────────┐
               │   Redis Cache   │            │  Apache Kafka   │            │   PostgreSQL    │
               │  (Real-time)    │            │ (Event Stream)  │            │  (Persistent)   │
               └─────────────────┘            └────────┬────────┘            └─────────────────┘
                                                       │
                                                       ▼
                                              ┌─────────────────┐
                                              │ Analytics Engine│
                                              │ (Aggregations)  │
                                              └─────────────────┘
```

## 🚀 Key Features

### 1. High-Performance Event Tracking
- Async event ingestion handling 100K+ events/second
- Batch processing for efficiency
- Automatic retry with exponential backoff
- Event validation and enrichment

### 2. A/B Testing Engine
- Multi-variant experiment support
- Consistent user bucketing using MurmurHash3
- Statistical significance calculations (Chi-squared, T-test)
- Automatic winner detection
- Experiment lifecycle management

### 3. Funnel Analytics
- Real-time funnel visualization
- Drop-off analysis with cohort comparisons
- Time-based funnel analysis
- Custom event sequencing

### 4. Feature Flags
- Instant feature toggles
- Percentage-based rollouts
- User segment targeting
- Environment-specific flags

### 5. User Segmentation
- Behavioral segmentation
- Attribute-based filtering
- Dynamic segment updates
- Cohort analysis

## 📊 Performance Benchmarks

| Metric | Value |
|--------|-------|
| Event Ingestion | 100,000+ events/sec |
| API Latency (p50) | 12ms |
| API Latency (p99) | 45ms |
| Experiment Assignment | <5ms |
| Funnel Query | <100ms |

## 🛠️ Tech Stack

- **Language**: Python 3.11+
- **Framework**: FastAPI (async/await)
- **Database**: PostgreSQL 15 with TimescaleDB
- **Cache**: Redis 7.0 (with Redis Streams)
- **Message Queue**: Apache Kafka
- **Containerization**: Docker & Docker Compose
- **Testing**: pytest with async support

## 📦 Installation

### Prerequisites
- Python 3.11+
- PostgreSQL 15+
- Redis 7.0+
- Docker (optional)

### Quick Start

```bash
# Clone the repository
git clone https://github.com/rajasekhar-vaka/growth-analytics-platform.git
cd growth-analytics-platform

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env with your configuration

# Run database migrations
python scripts/migrate.py

# Start the server
uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload
```

### Docker Deployment

```bash
# Build and run all services
docker-compose up -d

# View logs
docker-compose logs -f api
```

## 📡 API Reference

### Event Tracking

```bash
# Track a single event
POST /api/v1/events
{
  "user_id": "user_123",
  "event_type": "page_view",
  "properties": {
    "page": "/checkout",
    "referrer": "/cart"
  },
  "timestamp": "2024-01-15T10:30:00Z"
}

# Batch event tracking
POST /api/v1/events/batch
{
  "events": [
    {"user_id": "user_123", "event_type": "click", "properties": {...}},
    {"user_id": "user_456", "event_type": "purchase", "properties": {...}}
  ]
}
```

### A/B Testing

```bash
# Create an experiment
POST /api/v1/experiments
{
  "name": "checkout_button_color",
  "description": "Test impact of button color on conversion",
  "variants": [
    {"name": "control", "weight": 50},
    {"name": "variant_a", "weight": 50}
  ],
  "metrics": ["checkout_completion", "revenue_per_user"]
}

# Get experiment assignment for user
GET /api/v1/experiments/{experiment_id}/assign?user_id=user_123

# Get experiment results with statistical analysis
GET /api/v1/experiments/{experiment_id}/results
```

### Funnel Analytics

```bash
# Define and query a funnel
POST /api/v1/funnels/analyze
{
  "name": "purchase_funnel",
  "steps": ["page_view", "add_to_cart", "checkout_start", "purchase"],
  "date_range": {
    "start": "2024-01-01",
    "end": "2024-01-31"
  },
  "filters": {
    "platform": "web"
  }
}
```

### Feature Flags

```bash
# Create a feature flag
POST /api/v1/flags
{
  "key": "new_onboarding_flow",
  "enabled": true,
  "rollout_percentage": 25,
  "targeting_rules": [
    {"attribute": "country", "operator": "in", "values": ["US", "CA"]}
  ]
}

# Evaluate flag for user
GET /api/v1/flags/{flag_key}/evaluate?user_id=user_123
```

## 🧪 Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=html

# Run specific test file
pytest tests/test_experiments.py -v

# Run async tests
pytest tests/test_events.py -v --asyncio-mode=auto
```

## 📈 Usage Examples

### Setting Up an A/B Test

```python
from growth_analytics import GrowthClient

client = GrowthClient(api_key="your_api_key")

# Create experiment
experiment = client.experiments.create(
    name="pricing_page_v2",
    variants=[
        {"name": "control", "weight": 50},
        {"name": "new_design", "weight": 50}
    ],
    metrics=["signup_rate", "time_on_page"]
)

# Assign user to variant
assignment = client.experiments.assign(
    experiment_id=experiment.id,
    user_id="user_123"
)

# Track conversion
client.track(
    user_id="user_123",
    event="signup",
    properties={"experiment": experiment.id, "variant": assignment.variant}
)
```

### Analyzing a Conversion Funnel

```python
# Define funnel steps
funnel_result = client.funnels.analyze(
    steps=["landing_page", "signup_start", "email_verified", "first_action"],
    date_range=("2024-01-01", "2024-01-31"),
    segment={"acquisition_channel": "organic"}
)

print(f"Overall conversion: {funnel_result.conversion_rate:.2%}")
for step in funnel_result.steps:
    print(f"{step.name}: {step.users} users ({step.drop_off:.2%} drop-off)")
```

## 🔧 Configuration

Key environment variables:

```env
# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/growth_analytics
REDIS_URL=redis://localhost:6379/0

# Kafka
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
KAFKA_TOPIC_EVENTS=growth_events

# API
API_KEY_SECRET=your-secret-key
RATE_LIMIT_PER_MINUTE=1000

# Feature Flags
DEFAULT_ROLLOUT_PERCENTAGE=0
```

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 👤 Author

**Rajasekhar Reddy Vaka**
- LinkedIn: [Rajasekhar Reddy Vaka](https://linkedin.com/in/rajasekhar-reddy-vaka)
- Email: raja191913@outlook.com

---

Built with ❤️ for growth engineering teams who need reliable, scalable analytics infrastructure.

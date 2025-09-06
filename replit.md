# Overview

Smart Attendance System is a web-based application built with Flask that enables QR code-based student attendance tracking. The system allows students to mark their attendance by scanning QR codes with their device cameras, while providing administrators with comprehensive attendance reports and analytics. The application features a real-time QR scanner interface and an admin dashboard for monitoring attendance patterns.

# User Preferences

Preferred communication style: Simple, everyday language.

# System Architecture

## Frontend Architecture
The application uses a server-side rendered architecture with Flask templates and Bootstrap for responsive UI design. The frontend consists of:

- **Template Engine**: Jinja2 templating with a base template system for consistent layout
- **CSS Framework**: Bootstrap with dark theme support for modern UI components
- **JavaScript Integration**: Client-side QR code scanning capabilities using device cameras
- **Icon System**: Font Awesome for consistent iconography throughout the application

## Backend Architecture
The backend follows a monolithic Flask architecture with the following components:

- **Application Structure**: Minimal app.py entry point with main logic in main.py following Flask best practices
- **Database Layer**: Direct SQLite integration with custom connection management and row factory for easier data access
- **Route Handling**: RESTful endpoints for attendance marking, admin dashboard, and data export functionality
- **Data Processing**: Pandas integration for attendance report generation and Excel export capabilities

## Data Storage
The system uses SQLite as the primary database with a simple but effective schema:

- **Students Table**: Stores student registration numbers and names with unique constraints
- **Attendance Table**: Records attendance events with foreign key relationships and date-based uniqueness constraints
- **Database Management**: Automatic table creation and sample data seeding through initialization scripts

## Authentication and Authorization
Currently implements basic session management with planned expansion for more robust authentication:

- **Session Handling**: Flask sessions with configurable secret keys
- **Access Control**: Simple admin/student role separation through route-based access
- **Security**: Environment-based configuration for sensitive data

# External Dependencies

## Core Framework Dependencies
- **Flask**: Web framework for routing, templating, and session management
- **SQLite3**: Embedded database for data persistence
- **Pandas**: Data analysis and Excel file generation for attendance reports

## Frontend Libraries
- **Bootstrap CDN**: Responsive CSS framework with dark theme support
- **Font Awesome CDN**: Icon library for UI elements
- **QR Code Scanner Library**: Client-side JavaScript library for camera-based QR code reading

## Development Tools
- **Python Logging**: Built-in logging system for debugging and monitoring
- **Pathlib**: Modern file system path handling
- **IO Modules**: In-memory file handling for report generation

## Planned Integrations
The architecture supports future integration with:
- Email notification systems for attendance alerts
- External authentication providers
- Cloud storage for backup and synchronization
- Mobile app APIs for dedicated scanner applications
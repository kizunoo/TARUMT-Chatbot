```mermaid
erDiagram
    users ||--o{ enrollments           : "enrolled in"
    programs ||--o{ enrollments         : "has students"
    users ||--o{ chat_history           : "generates"
    users ||--o{ chat_sessions          : "owns"
    chat_sessions ||--o{ chat_messages  : "contains"
    users ||--o{ event_rsvps            : "RSVPs"
    campus_events ||--o{ event_rsvps    : "receives"
    users ||--o{ student_scholarships   : "applies for"
    scholarships ||--o{ student_scholarships : "applied by"

    users {
        String  student_id        PK
        String  student_name
        String  password_hash
        Boolean is_admin
        DateTime created_at
        String  birthday
        String  interested_campus
        Boolean is_student
        String  faculty_interest
        String  academic_level
        String  phone_number
        Text    home_address
        Integer academic_year
        Integer current_semester
        Float   semester_fees
        Boolean fees_outstanding
        Text    fees_history
        Text    current_subjects
    }

    programs {
        String  program_code         PK
        String  program_name
        Float   tuition_fee
        String  department
        Text    minimum_requirements
    }

    scholarships {
        Integer scholarship_id   PK
        String  name
        Text    criteria
        Float   coverage_amount
    }

    enrollments {
        Integer enrollment_id PK
        String  student_id    FK
        String  program_code  FK
        Float   cgpa
        String  status
        String  intake_batch
    }

    chat_history {
        Integer  id          PK
        String   student_id  FK
        String   sender_role
        Text     message
        DateTime timestamp
    }

    chat_sessions {
        Integer  id         PK
        String   student_id FK
        String   title
        DateTime created_at
    }

    chat_messages {
        Integer  id         PK
        Integer  session_id FK
        String   role
        Text     content
        Text     sources
        DateTime created_at
    }

    campus_events {
        Integer  event_id           PK
        String   source
        Text     post_text
        DateTime date_posted
        Text     extracted_keywords
        String   post_url
        Text     raw_json
        DateTime synced_at
    }

    event_rsvps {
        Integer id         PK
        String  student_id FK
        Integer event_id   FK
        String  status
    }

    student_scholarships {
        Integer id                 PK
        String  student_id         FK
        Integer scholarship_id     FK
        String  application_status
    }
```

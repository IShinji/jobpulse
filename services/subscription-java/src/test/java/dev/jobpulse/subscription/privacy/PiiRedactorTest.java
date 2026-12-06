package dev.jobpulse.subscription.privacy;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class PiiRedactorTest {

    @Test
    void redactsEnglishResume() {
        String in = "Jane Roe\nEmail: jane.roe+jobs@example.org | Phone: (206) 555-0142 / +1 425-555-0199\n"
                + "Address: 1234 Pine Street, Apt 5, Seattle, WA 98101\nSkills: Java, Kafka, 5 years";
        String out = PiiRedactor.redact(in);
        assertThat(out).doesNotContain("jane.roe", "555-0142", "555-0199", "1234 Pine Street", "98101");
        assertThat(out).contains("[EMAIL]", "[PHONE]", "[ADDRESS]", "Skills: Java, Kafka, 5 years");
    }

    @Test
    void redactsChineseResume() {
        String in = "张三 邮箱：zhangsan@example.org 手机：138 1234 5678 电话 010-12345678\n"
                + "地址：北京市海淀区中关村大街27号院3号楼\n技能：Java、Spring，工作 6 年";
        String out = PiiRedactor.redact(in);
        assertThat(out).doesNotContain("zhangsan@", "138 1234 5678", "12345678", "中关村大街27号");
        assertThat(out).contains("[EMAIL]", "[PHONE]", "[ADDRESS]", "技能：Java、Spring，工作 6 年");
    }

    @Test
    void leavesYearsAndVersionsAlone() {
        String in = "2019-2023 Java 21, Spring Boot 3.5.16, 99.9% uptime";
        assertThat(PiiRedactor.redact(in)).isEqualTo(in);
        assertThat(PiiRedactor.redact(null)).isNull();
    }
}

package com.ohadapps.beehive

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Lightweight markdown for chat bubbles: headings, bold, italic, inline
 * code, bullet/numbered lists and fenced code blocks. Deliberately no
 * external dependency (Markwon/compose-markdown would add JitPack or
 * compileSdk risk); this renders partial streamed text without breaking.
 */
@Composable
fun MarkdownText(
    markdown: String,
    color: Color,
    fontSizeSp: Int = 16
) {
    val blocks = remember(markdown) { parseMarkdownBlocks(markdown) }
    SelectionContainer {
        Column {
            blocks.forEachIndexed { index, block ->
                if (index > 0) Spacer(Modifier.height(6.dp))
                when (block) {
                    is MdBlock.Heading -> Text(
                        text = inlineMarkdown(block.text),
                        color = color,
                        fontSize = (fontSizeSp + 3).sp,
                        fontWeight = FontWeight.Bold,
                        lineHeight = (fontSizeSp + 9).sp
                    )
                    is MdBlock.Paragraph -> Text(
                        text = inlineMarkdown(block.text),
                        color = color,
                        fontSize = fontSizeSp.sp,
                        lineHeight = (fontSizeSp + 7).sp
                    )
                    is MdBlock.Bullet -> Row(modifier = Modifier.fillMaxWidth()) {
                        Text(
                            text = block.marker,
                            color = BeeYellow,
                            fontSize = fontSizeSp.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = inlineMarkdown(block.text),
                            color = color,
                            fontSize = fontSizeSp.sp,
                            lineHeight = (fontSizeSp + 7).sp,
                            modifier = Modifier.weight(1f)
                        )
                    }
                    is MdBlock.Code -> Text(
                        text = block.text,
                        color = BeeText,
                        fontSize = (fontSizeSp - 2).sp,
                        fontFamily = FontFamily.Monospace,
                        lineHeight = (fontSizeSp + 4).sp,
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(BeeCodeBg, RoundedCornerShape(8.dp))
                            .padding(horizontal = 12.dp, vertical = 10.dp)
                    )
                }
            }
        }
    }
}

private sealed class MdBlock {
    data class Heading(val text: String) : MdBlock()
    data class Paragraph(val text: String) : MdBlock()
    data class Bullet(val marker: String, val text: String) : MdBlock()
    data class Code(val text: String) : MdBlock()
}

private fun parseMarkdownBlocks(markdown: String): List<MdBlock> {
    val blocks = mutableListOf<MdBlock>()
    val lines = markdown.lines()
    var i = 0
    val paragraph = StringBuilder()
    fun flushParagraph() {
        val text = paragraph.toString().trim()
        if (text.isNotBlank()) blocks.add(MdBlock.Paragraph(text))
        paragraph.clear()
    }
    while (i < lines.size) {
        val line = lines[i]
        val trimmed = line.trim()
        when {
            trimmed.startsWith("```") -> {
                flushParagraph()
                val code = StringBuilder()
                i++
                while (i < lines.size && !lines[i].trim().startsWith("```")) {
                    code.append(lines[i]).append("\n")
                    i++
                }
                blocks.add(MdBlock.Code(code.toString().trimEnd()))
            }
            trimmed.startsWith("#") -> {
                flushParagraph()
                blocks.add(
                    MdBlock.Heading(trimmed.trimStart('#').trim())
                )
            }
            trimmed.startsWith("- ") || trimmed.startsWith("* ") ||
                trimmed.startsWith("• ") -> {
                flushParagraph()
                blocks.add(MdBlock.Bullet("•", trimmed.substring(2).trim()))
            }
            Regex("^\\d+[.)]\\s+.*").matches(trimmed) -> {
                flushParagraph()
                val marker = trimmed.substringBefore(' ') 
                val rest = trimmed.substringAfter(' ').trim()
                blocks.add(MdBlock.Bullet(marker, rest))
            }
            trimmed.isBlank() -> flushParagraph()
            else -> {
                if (paragraph.isNotEmpty()) paragraph.append(" ")
                paragraph.append(trimmed)
            }
        }
        i++
    }
    flushParagraph()
    if (blocks.isEmpty() && markdown.isNotBlank()) {
        blocks.add(MdBlock.Paragraph(markdown.trim()))
    }
    return blocks
}

/** Bold, italic and inline code spans. Unclosed markers stay literal. */
private fun inlineMarkdown(text: String): AnnotatedString =
    buildAnnotatedString {
        var i = 0
        while (i < text.length) {
            when {
                text.startsWith("**", i) -> {
                    val end = text.indexOf("**", i + 2)
                    if (end > i + 2) {
                        withStyle(SpanStyle(fontWeight = FontWeight.Bold)) {
                            append(inlineMarkdown(text.substring(i + 2, end)))
                        }
                        i = end + 2
                    } else {
                        append(text[i]); i++
                    }
                }
                text[i] == '`' -> {
                    val end = text.indexOf('`', i + 1)
                    if (end > i + 1) {
                        withStyle(
                            SpanStyle(
                                fontFamily = FontFamily.Monospace,
                                background = BeeCodeBg,
                                color = BeeYellow
                            )
                        ) {
                            append(text.substring(i + 1, end))
                        }
                        i = end + 1
                    } else {
                        append(text[i]); i++
                    }
                }
                text[i] == '*' || text[i] == '_' -> {
                    val end = text.indexOf(text[i], i + 1)
                    if (end > i + 1) {
                        withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
                            append(text.substring(i + 1, end))
                        }
                        i = end + 1
                    } else {
                        append(text[i]); i++
                    }
                }
                else -> {
                    append(text[i]); i++
                }
            }
        }
    }

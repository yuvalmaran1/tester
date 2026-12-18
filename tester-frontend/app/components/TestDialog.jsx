'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    Grid,
    LinearProgress,
    Tab,
    Tabs,
    Typography
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import axios from 'axios';
import _ from "lodash";
import Markdown from 'markdown-to-jsx';
import * as React from 'react';
import ManualControlPanel from './ManualControlPanel';

const MarkdownImageContext = React.createContext({ images: {}, maxWidth: 100 });

const MarkdownImage = ({ src, alt, ...props }) => {
    const { images, maxWidth } = React.useContext(MarkdownImageContext);

    return (
        <Box
            component="img"
            src={images[src] || src}
            alt={alt || ''}
            {...props}
            sx={{
                display: 'block',
                maxWidth: `${maxWidth}%`,
                maxHeight: '60vh',
                width: 'auto',
                height: 'auto',
                mx: 'auto',
                my: 1,
                borderRadius: '6px'
            }}
        />
    );
};

const createMarkdownOptions = (theme) => ({
    disableParsingRawHTML: true,
    overrides: {
        h1: { props: { style: { fontSize: '1.75rem', margin: '0 0 16px' } } },
        h2: { props: { style: { fontSize: '1.4rem', margin: '24px 0 12px' } } },
        h3: { props: { style: { fontSize: '1.15rem', margin: '20px 0 8px' } } },
        p: { props: { style: { lineHeight: 1.65, margin: '0 0 12px' } } },
        a: { props: { target: '_blank', rel: 'noopener noreferrer' } },
        img: { component: MarkdownImage },
        code: { props: { style: { background: theme.palette.action.hover, color: theme.palette.text.primary, padding: '2px 5px', borderRadius: '4px' } } },
        pre: { props: { style: { overflowX: 'auto', background: theme.palette.action.hover, color: theme.palette.text.primary, padding: '12px', borderRadius: '6px' } } },
        blockquote: { props: { style: { color: theme.palette.text.secondary, margin: '16px 0', paddingLeft: '16px', borderLeft: `4px solid ${theme.palette.divider}` } } }
    }
});

export default function TestDialog(props) {
    const theme = useTheme();
    const { onClose, data } = props;
    const [responseData, setResponseData] = React.useState(_.get(data, 'defaults', {}));
    const show = _.get(data, 'show', false);
    const manualControls = _.get(data, 'manual_controls', []) || [];
    const hasManualControls = Array.isArray(manualControls) && manualControls.length > 0;
    const manualControlsKey = hasManualControls ? manualControls.join(',') : '';

    const [descriptors, setDescriptors] = React.useState({});
    const [activeControlId, setActiveControlId] = React.useState('');
    const [controlsLoading, setControlsLoading] = React.useState(false);
    const [controlsError, setControlsError] = React.useState('');

    React.useEffect(() => {
        if (show) {
            setResponseData(_.get(data, 'defaults', {}));
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [show]);

    React.useEffect(() => {
        if (!show || !hasManualControls) {
            setDescriptors({});
            setActiveControlId('');
            setControlsError('');
            setControlsLoading(false);
            return;
        }
        let cancelled = false;
        const ids = manualControlsKey.split(',').filter(Boolean);
        setActiveControlId((prev) => (ids.includes(prev) ? prev : ids[0] || ''));
        setControlsLoading(true);
        setControlsError('');

        Promise.all(
            ids.map((id) =>
                axios
                    .get(`/api/controls/${encodeURIComponent(id)}`, { validateStatus: () => true })
                    .then((resp) => ({ id, status: resp.status, data: resp.data }))
                    .catch((err) => ({ id, status: 500, data: { error: err?.message || 'Request failed' } }))
            )
        ).then((results) => {
            if (cancelled) return;
            const next = {};
            const errors = [];
            for (const r of results) {
                if (r.status >= 400) {
                    errors.push(`${r.id}: ${r.data?.error || `HTTP ${r.status}`}`);
                } else {
                    next[r.id] = r.data;
                }
            }
            setDescriptors(next);
            setControlsError(errors.join('; '));
            setControlsLoading(false);
        });

        return () => {
            cancelled = true;
        };
    }, [show, hasManualControls, manualControlsKey]);

    const handleClose = () => {
        /* ignore */
        /*onClose("Cancel", responseData);*/
    };

    const isPrimaryResponse = (rsp) => {
        const lower = rsp.toLowerCase();
        return lower === 'ok' || lower === 'yes' || lower === 'done' || lower === 'exit';
    };

    const renderResponseButtons = (compact = false) => (
        <Box sx={{
            display: 'flex',
            gap: compact ? 1.5 : 2,
            flexWrap: 'wrap',
            justifyContent: compact ? 'flex-end' : 'center'
        }}>
            {_.get(data, 'responses', []).map((rsp, index) => {
                const lower = rsp.toLowerCase();
                const isExit = lower === 'exit';
                const primary = isPrimaryResponse(rsp);
                return (
                    <Button
                        key={index}
                        onClick={() => onClose({ rsp }, responseData)}
                        variant={primary ? 'contained' : 'outlined'}
                        color={isExit ? 'error' : 'primary'}
                        sx={{
                            minWidth: compact ? 110 : 120,
                            height: compact ? 38 : 48,
                            borderRadius: compact ? '8px' : '12px',
                            fontWeight: 600,
                            ...(!primary ? {
                                borderColor: theme.palette.text.secondary,
                                color: theme.palette.text.secondary,
                                '&:hover': {
                                    borderColor: theme.palette.text.primary,
                                    backgroundColor: alpha(theme.palette.text.primary, 0.06)
                                }
                            } : {})
                        }}
                    >
                        {rsp}
                    </Button>
                );
            })}
        </Box>
    );

    const activeDescriptor = activeControlId ? descriptors[activeControlId] : null;

    return (
        <Dialog
            open={show}
            onClose={handleClose}
            maxWidth={hasManualControls ? 'xl' : 'md'}
            fullWidth
            PaperProps={{
                sx: {
                    borderRadius: '8px',
                    boxShadow: '0 20px 40px -10px rgba(0, 0, 0, 0.15), 0 10px 20px -5px rgba(0, 0, 0, 0.1)',
                    ...(hasManualControls ? {
                        height: '90vh',
                        maxHeight: '90vh',
                        display: 'flex',
                        flexDirection: 'column',
                    } : {})
                }
            }}
        >
            <DialogTitle sx={{
                py: hasManualControls ? 1.5 : 2,
                px: 3,
                borderBottom: `1px solid ${theme.palette.divider}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 2,
                flexWrap: 'wrap',
            }}>
                <Box sx={{ minWidth: 0 }}>
                    <Typography variant={hasManualControls ? 'h6' : 'h5'} sx={{
                        fontWeight: 600,
                        color: 'text.primary'
                    }}>
                        {_.get(data, 'title', 'Test Dialog')}
                    </Typography>
                    {hasManualControls && _.get(data, 'text', '') && (
                        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25 }}>
                            {_.get(data, 'text', '')}
                        </Typography>
                    )}
                </Box>
                {hasManualControls && renderResponseButtons(true)}
            </DialogTitle>

            <DialogContent sx={{ p: hasManualControls ? 2 : 3, flex: hasManualControls ? 1 : undefined, overflowY: 'auto' }}>
                {hasManualControls ? (
                    <Box>
                        {manualControls.length > 1 && (
                            <Box sx={{ borderBottom: `1px solid ${theme.palette.divider}`, mb: 1.5 }}>
                                <Tabs
                                    value={activeControlId || false}
                                    onChange={(_, val) => setActiveControlId(val)}
                                    variant="scrollable"
                                    scrollButtons="auto"
                                    sx={{
                                        minHeight: 36,
                                        '& .MuiTab-root': {
                                            minHeight: 36,
                                            py: 0.5,
                                            textTransform: 'none',
                                            fontWeight: 600,
                                        }
                                    }}
                                >
                                    {manualControls.map((id) => (
                                        <Tab key={id} value={id} label={descriptors[id]?.name || id} />
                                    ))}
                                </Tabs>
                            </Box>
                        )}

                        {controlsError && (
                            <Alert severity="error" sx={{ mb: 1.5 }}>
                                {controlsError}
                            </Alert>
                        )}

                        {controlsLoading && !activeDescriptor ? (
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, py: 4 }}>
                                <CircularProgress size={20} />
                                <Typography variant="body2" color="text.secondary">
                                    Loading manual controls…
                                </Typography>
                            </Box>
                        ) : activeDescriptor ? (
                            <ManualControlPanel
                                descriptor={activeDescriptor}
                                disabled={false}
                                embedded
                            />
                        ) : null}
                    </Box>
                ) : (
                    <Grid container spacing={3}>
                        <Grid item xs={12}>
                            {_.get(data, 'text', '') && (
                                <Typography variant="body1" sx={{
                                    color: 'text.secondary',
                                    lineHeight: 1.6,
                                    mb: _.get(data, 'markdown', '') ? 2 : 0
                                }}>
                                    {_.get(data, 'text', '')}
                                </Typography>
                            )}
                            {_.get(data, 'markdown', '') && (
                                <MarkdownImageContext.Provider value={{
                                    images: _.get(data, 'markdown_images', {}),
                                    maxWidth: _.get(data, 'image_max_width', 100)
                                }}>
                                    <Box data-testid="dialog-markdown" sx={{ color: 'text.primary', overflowWrap: 'anywhere' }}>
                                        <Markdown options={createMarkdownOptions(theme)}>
                                            {_.get(data, 'markdown', '')}
                                        </Markdown>
                                    </Box>
                                </MarkdownImageContext.Provider>
                            )}
                        </Grid>

                        {_.get(data, 'schema', {}).properties && Object.keys(_.get(data, 'schema', {}).properties).length > 0 && (
                            <Grid item xs={12}>
                                <Box sx={{
                                    backgroundColor: 'background.default',
                                    borderRadius: '12px',
                                    p: 3,
                                    border: `1px solid ${theme.palette.divider}`,
                                    // JSONForms vertical layouts render controls with zero vertical spacing
                                    '& .MuiGrid-container.MuiGrid-direction-xs-column': { rowGap: 2.5 },
                                }}>
                                    <JsonForms
                                        schema={_.get(data, 'schema', { "type": "object", "properties": {} })}
                                        uischema={_.get(data, 'uischema') || undefined}
                                        data={responseData}
                                        renderers={materialRenderers}
                                        cells={materialCells}
                                        onChange={({ data, errors }) => setResponseData(data)}
                                    />
                                </Box>
                            </Grid>
                        )}

                        <Grid item xs={12}>
                            <Box sx={{ mb: 2 }}>
                                <Typography variant="body2" sx={{
                                    color: 'text.secondary',
                                    mb: 1
                                }}>
                                    Progress: {Math.round(_.get(data, 'progress', 0))}%
                                </Typography>
                                <LinearProgress
                                    variant="determinate"
                                    value={_.get(data, 'progress', 0)}
                                    sx={{
                                        height: 8,
                                        borderRadius: 4,
                                        backgroundColor: theme.palette.divider,
                                        '& .MuiLinearProgress-bar': {
                                            borderRadius: 4,
                                            backgroundColor: theme.palette.primary.main
                                        }
                                    }}
                                />
                            </Box>
                        </Grid>

                        <Grid item xs={12}>
                            {renderResponseButtons(false)}
                        </Grid>
                    </Grid>
                )}
            </DialogContent>

            {hasManualControls && (
                <DialogActions sx={{ px: 3, py: 1.25, borderTop: `1px solid ${theme.palette.divider}` }}>
                    {renderResponseButtons(true)}
                </DialogActions>
            )}
        </Dialog>
    );
}
